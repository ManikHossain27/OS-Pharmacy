"""What a screen offers the signed-in user: a rough, generic count of its create / edit / delete controls.

Used by the incremental role test. The count is a heuristic, not a map of the app: it counts visible buttons and links whose text starts with
Add / New / Create (create), is Edit (edit) or Delete / Remove (delete), plus the icons in the action cell of each table row (the app's row
icons carry no label: view, edit and delete are plain svg icons). ``rows`` tells whether a row-level check is possible at all.
"""
from __future__ import annotations

_JS = r"""() => {
    const main = document.querySelector('main') || document.body;
    const visible = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden'; };
    const texts = [...main.querySelectorAll('button, a, [role=button], [role=menuitem]')].filter(visible)
        .map(e => (e.innerText || e.getAttribute('aria-label') || e.getAttribute('title') || '').replace(/\s+/g, ' ').trim());
    const rows = [...main.querySelectorAll('tr.ant-table-row')];
    const icons = rows.map(tr => { const td = tr.querySelector('td:last-child'); return td ? [...td.querySelectorAll('svg')].filter(visible).length : 0; });
    return {
        create: texts.filter(t => /^\+?\s*(add|new|create)\b/i.test(t)).length,
        edit: texts.filter(t => /^edit\b/i.test(t)).length,
        delete: texts.filter(t => /^(delete|remove)\b/i.test(t)).length,
        rows: rows.length,
        row_icons: icons.length ? Math.max(...icons) : 0,
    }; }"""


def signature(page) -> dict:
    """{'create', 'edit', 'delete', 'rows', 'row_icons'} of the page as it is now."""
    try:
        return page.evaluate(_JS)
    except Exception:
        return {"create": 0, "edit": 0, "delete": 0, "rows": 0, "row_icons": 0}
