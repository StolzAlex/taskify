# Translations, manuals and UI

Read this before changing anything the user can see.

## Texts

- Wording: *Contact* and *Project* in anything visible (not "customer", "group", "publisher"). Code names stay as they are for now (`CLAUDE.md`).
- Python: `_('text')` from `flask_babel` (`_l` for lazy strings at module level). Templates: `{{ _('text') }}`. Use named placeholders (`%(name)s`), never string concatenation, so that both languages can reorder.
- Languages: `en` and `de`. English is the source text, but **both** catalogues must contain every entry.

## Workflow for every visible change

```bash
pybabel extract -F babel.cfg -k _l -o messages.pot .
pybabel update -i messages.pot -d translations
# fill in msgstr in translations/de and translations/en, remove "fuzzy" marks that you checked
pybabel compile -d translations
```

The compiled `.mo` files are committed and used in production. Check afterwards that no entry is left empty or fuzzy for the new texts. `messages.pot` exists in the root and in `translations/`; renew the one the extract command writes and keep the other consistent with it.

## Manuals

`docs/manual-employee.md`, `manual-manager.md`, `manual-admin.md`, `manual-customers.md` (the contact guide), each with a `.de.md` twin, are rendered on `/help` and `/customer/help` according to the role (an admin previewing a role sees that role's manual). The list is `MANUALS` in `app.py`.

Change the English and German manual together, in the same wording style: second person, short sections, features described from the user's side. A new feature that changes behaviour belongs in the manual of the role that uses it, and in `README.md` if it adds a setting or a command (also `.env.example`).

## Look and feel

- Top navigation bar black (`#2b2b2b`), card headers blue, buttons that save or confirm slate grey, other buttons light blue, AI elements flat light teal with the sparkles symbol and an **AI** tag. Do not restyle colours unasked.
- Calm and compact: when something is too prominent, reduce size, spacing or alignment instead of changing colour. Tables stay readable at about 1000 CSS pixels.
- Bootstrap 5, Bootstrap Icons, Inter and Quill are vendored in `static/vendor`; add new assets there, not via CDN. Page scripts are small files in `static/`.
- Mark internal tickets and internal notes visibly; a button that sends text says whether the contact gets it (**Send to contact** or **Save internal note**).
