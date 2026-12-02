"""Attnd's brand center (batch 7): logo, mark, app icon, colours, type, voice, do's and don'ts and a zip of the files.
Drawn twice: the public copy at /brand/ (home.views.brand_public) and Platform → Brand for staff
(platform_admin.views_arch.brand); both include design/_brand_body.html."""

from django.http import HttpResponse
from django.shortcuts import render

BRAND = {
    'colours': [('Brand purple', '#431F86', 'Fills, the app icon, buttons'), ('Purple (dark mode)', '#9D7BEA', 'Tint on dark'),
                ('Highlight', '#7B4FD6', 'Gradients, highlights'), ('Soft lavender', '#F0EAFC', 'Tinted backgrounds'),
                ('Ink', '#1B1830', 'Text'), ('Muted', '#6B6880', 'Secondary text')],
    'voice': ['Plain words, short sentences: say what happens ("Publish 5 changes to 214 phones?").',
              'Friendly and direct, never cute; no exclamation marks in the product.',
              'Name things the way organizers do: places, schedule, notifications, the app.',
              'Times in the event’s zone, numbers with thousands separators.'],
    'do': ['Use the mark on white or the brand purple with clear space of one “a” height.',
           'Write "Attnd" with a capital A in text; the wordmark is lower case "attnd."',
           'Use the system font stack (no web fonts).'],
    'dont': ['Stretch, rotate, recolour or outline the mark.', 'Put the mark on busy photos without a plate.',
             'Use gradients other than purple → highlight.', 'Write ATTND in capitals or "Attend".'],
    'type': [('Headlines', 'System UI, 700, tight'), ('Body', 'System UI, 400, 1.5 line height'),
             ('Numbers', 'Tabular figures')],
    'files': [('App icon 1024 (PNG)', '/icon-512.png'), ('Icon 192 (PNG)', '/icon-192.png'),
              ('Favicon (ICO)', '/favicon.ico'), ('Apple touch icon 180 (PNG)', '/apple-touch-icon.png'),
              ('Maskable icon 512 (PNG)', '/icon-maskable-512.png')],
}

MARK_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 80" role="img" aria-label="attnd.">'
            '<text x="0" y="60" font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif" font-size="64" '
            'font-weight="800" fill="#431F86">attnd<tspan fill="#7B4FD6">.</tspan></text></svg>')
ICON_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="Attnd app icon">'
            '<rect width="512" height="512" rx="112" fill="#431F86"/><text x="256" y="330" text-anchor="middle" '
            'font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif" font-size="300" font-weight="800" '
            'fill="#fff">a<tspan fill="#B79CF2">.</tspan></text></svg>')


def brand_zip():
    import io
    import zipfile
    from pathlib import Path

    from django.conf import settings
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('attnd-wordmark.svg', MARK_SVG)
        zf.writestr('attnd-app-icon.svg', ICON_SVG)
        public_dir = Path(settings.BASE_DIR) / 'public'
        for _label, path in BRAND['files']:
            f = public_dir / path.lstrip('/')
            if f.exists():
                zf.write(f, f.name)
        src = Path(settings.BASE_DIR) / 'brand' / 'app-icon-1024.png'
        if src.exists():
            zf.write(src, 'attnd-app-icon-1024.png')
        zf.writestr('colours.txt', '\n'.join(f'{n}: {h} ({use})' for n, h, use in BRAND['colours']) + '\n')
    return out.getvalue()


def brand_response(request, template):
    """The brand center page (`template`), or ?download=zip / ?file=wordmark.svg|icon.svg."""
    if request.GET.get('download') == 'zip':
        response = HttpResponse(brand_zip(), content_type='application/zip')
        response['Content-Disposition'] = 'attachment; filename="attnd-brand.zip"'
        return response
    if request.GET.get('file') in ('wordmark.svg', 'icon.svg'):
        response = HttpResponse(MARK_SVG if request.GET['file'] == 'wordmark.svg' else ICON_SVG, content_type='image/svg+xml')
        response['Content-Disposition'] = f'attachment; filename="attnd-{request.GET["file"]}"'
        return response
    from django.conf import settings
    return render(request, template, {'b': BRAND, 'mark_svg': MARK_SVG, 'icon_svg': ICON_SVG,
                                      'site_url': settings.SITE_URL.rstrip('/')})
