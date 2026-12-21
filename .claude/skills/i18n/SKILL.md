---
name: i18n
description: Translate visible text in Taskify (de and en), compile the .mo files and update the manuals in both languages. Use whenever a template, flash message, mail text or manual changed.
---

# Translations and manuals

Details are in `docs/claude/i18n-ui.md`; read it if anything is unclear.

1. Mark new text with `_()` / `_l()` in code and templates.
2. Extract, update, translate:
   ```bash
   pybabel extract -F babel.cfg -k _l -o messages.pot .
   pybabel update -i messages.pot -d translations
   ```
   Fill every new entry in `translations/de/LC_MESSAGES/messages.po` and `translations/en/LC_MESSAGES/messages.po`.
3. Check that no entry for the new texts is empty or `fuzzy`:
   ```bash
   grep -n -B1 -A3 "fuzzy" translations/*/LC_MESSAGES/messages.po
   ```
4. Compile (the `.mo` files are committed): `pybabel compile -d translations`
5. Manuals: change the manual of the role that uses the feature in **both** languages, same wording style (second person, short sections): `docs/manual-<role>.md` and `docs/manual-<role>.de.md`. New setting or command: also `README.md` and `.env.example`.
6. Use the words *Contact* / *Kontakt* and *Project* / *Projekt*.
7. Run `python -m unittest` (it renders pages in German too) and report the result.
