#!/usr/bin/env python3
"""PreToolUse hook for Bash: enforces the hard rules from CLAUDE.md.

Exit 2 blocks the command and shows the message on stderr to Claude.
Rules:
  1. No git commit / push to main directly.
  2. deploy.sh only from a clean, up-to-date main.
  3. Never run the app or touch instance/ and uploads/ against real data.
  4. Never commit .env.
"""
import json
import os
import re
import subprocess
import sys


def git(*args):
    r = subprocess.run(['git', *args], capture_output=True, text=True,
                       cwd=os.environ.get('CLAUDE_PROJECT_DIR') or None)
    return r.returncode, r.stdout.strip()


def block(msg):
    print('Blocked by .claude/hooks/guard.py: ' + msg, file=sys.stderr)
    sys.exit(2)


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if data.get('tool_name') != 'Bash':
        return
    cmd = (data.get('tool_input') or {}).get('command', '')
    # Heredoc bodies are text, not commands.
    cmd = re.split(r'<<-?\s*[\'"]?\w+', cmd)[0]
    # Look at each simple command of a chain separately.
    parts = [p.strip() for p in re.split(r'&&|\|\||;|\n|\|', cmd) if p.strip()]

    for part in parts:
        # Command at the start of the part, after optional VAR=value prefixes.
        head = re.sub(r'^(\w+=\S*\s+)+', '', part)
        # 1. main is protected
        if re.match(r'git\s+(-C\s+\S+\s+)?commit\b', head):
            _, branch = git('branch', '--show-current')
            if branch == 'main':
                block('git commit on main. Create a feature branch and open a pull request.')
        if re.match(r'git\s+push\b', head) and re.search(r'(^|[\s:])main\b', head.split('push', 1)[1]):
            block('git push to main. Work on a feature branch and open a pull request.')

        # 2. deploy
        if re.match(r'(bash\s+|sh\s+)?\S*deploy\.sh\b', head):
            _, branch = git('branch', '--show-current')
            if branch != 'main':
                block(f'deploy from branch "{branch}". Deploy only from main after the pull request is merged.')
            _, status = git('status', '--porcelain')
            if status:
                block('deploy with uncommitted changes. git status must be clean.')
            git('fetch', 'origin', 'main')
            rc, behind = git('rev-list', '--count', 'HEAD..origin/main')
            rc2, ahead = git('rev-list', '--count', 'origin/main..HEAD')
            if rc == 0 and behind != '0':
                block('local main is behind origin/main. Pull first.')
            if rc2 == 0 and ahead != '0':
                block('local main has commits that are not on origin/main. Deploy only merged code.')
            # Reminder that cannot be checked here: tests and self-tests.
            print('deploy.sh preflight ok (main, clean, up to date). '
                  'Make sure python -m unittest and the admin self-tests passed.', file=sys.stderr)

        # 3. real data
        touches_data = re.search(r'(^|[\s=\'"/])(instance|uploads)(/|\s|$|\'|")', part)
        readonly = re.match(r'(ls|stat|du|df|git)\b', part)
        if touches_data and not readonly and not re.search(r'\bDATABASE_URL=', part):
            block('command touches instance/ or uploads/ (real database and files). '
                  'Use a throwaway database and upload folder, see docs/claude/testing.md.')
        runs_app = re.search(r'(\bpython3?\s+(\S+/)?app\.py\b|\bflask\s|\bimport\s+app\b|\bpython3?\s+(\S+/)?(inbound|dbtool|mantis)\.py\b)', part)
        if runs_app and not re.search(r'\bDATABASE_URL=', part):
            block('running the app or its commands without DATABASE_URL=<temporary sqlite file>. '
                  'The app creates tables and writes files on import. See docs/claude/testing.md.')

        # 4. .env
        if re.match(r'git\s+(add|commit)\b', head) and re.search(r'(^|[\s/])\.env(\s|$)', part):
            block('.env must never be committed.')
        if re.match(r'git\s+add\s+(-f|--force)\b', head):
            block('git add --force could add ignored files such as .env. Add files by name.')


main()
