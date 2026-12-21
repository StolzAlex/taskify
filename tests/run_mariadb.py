"""Run the unchanged test suite against a throwaway MariaDB with a table prefix.

usage: python tests/run_mariadb.py PORT PREFIX [unittest arguments]   (see docs/claude/testing.md)
The tests wipe DATABASE_URL and block sockets while the app is imported; this
wrapper puts the MariaDB settings back right after that and lets exactly one
address through. The repository's tests stay untouched.
"""
import os
import socket
import sys
import unittest

port, prefix, args = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
url = f'mysql+pymysql://root:testonly@127.0.0.1:{port}/taskify_test?charset=utf8mb4'
real_connect = socket.socket.connect
real_update = os.environ.update


def guarded_connect(self, address):
    if tuple(address)[:2] == ('127.0.0.1', port):
        return real_connect(self, address)
    raise ConnectionRefusedError(111, 'Connection refused (tests have no network)')


def update(*a, **kw):
    real_update(*a, **kw)
    if 'DATABASE_URL' in kw:                       # the call of _load_app
        real_update(DATABASE_URL=url, TASKIFY_TABLE_PREFIX=prefix)
        socket.socket.connect = guarded_connect


os.environ.update = update
sys.path.insert(0, os.getcwd())
unittest.main(module=None, argv=['unittest', *(args or ['discover', '-s', 'tests', '-t', '.'])])
