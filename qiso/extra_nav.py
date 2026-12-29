"""Navigation links for the About and History pages."""
import re


def add_links(doc, path):
    def fix(m):
        inner = m.group(2)
        add = ''
        for href, label in (('/history', 'History'), ('/about', 'About'), ('/sharp', 'Sharp Money')):
            if f'href="{href}"' not in inner:
                active = ' active' if path == href else ''
                add += f'<a class="nav-link{active}" href="{href}">{label}</a>'
        if not add:
            return m.group(0)
        # The daily navigation can contain the logo and ticker inside the same container.
        anchor = re.search(r'<a class="rcr-corner-chip"|<div class="rcr-ticker"', inner)
        if anchor:
            inner = inner[:anchor.start()] + add + inner[anchor.start():]
        else:
            inner += add
        return m.group(1) + inner + m.group(3)

    doc = re.sub(r'(<div class="nav-links"[^>]*>)(.*?)(</div>)', fix, doc, count=1, flags=re.S)
    if path == '/daily' and 'id="qiso-extra-nav-css"' not in doc and '</head>' in doc:
        css = ('<style id="qiso-extra-nav-css">@media(max-width:760px){'
               '.topbar .nav-links{flex-wrap:wrap!important;width:100%!important;min-width:0!important}'
               '}</style>')
        i = doc.rfind('</head>')
        doc = doc[:i] + css + doc[i:]
    return doc
