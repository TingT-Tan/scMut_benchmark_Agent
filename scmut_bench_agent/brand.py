"""Original code-native scMut mark, shared by workspace, report and favicon."""
import base64
SVG='''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><path d="M24 3C13 3 5 12 5 24s8 21 19 21 19-9 19-21S35 3 24 3Z" fill="#0a5962" stroke="#8bd4d1" stroke-width="1.5"/><g fill="none" stroke="#e1f5f2" stroke-width="2.3" stroke-linecap="round"><path d="M18 11c0 11 12 15 12 26M30 11c0 11-12 15-12 26"/><path d="m19 14 10 0m-8 7 6 0m-6 6 6 0m-8 7 10 0"/></g><circle cx="29" cy="16" r="4.2" fill="#ffbd69" stroke="#0a5962" stroke-width="1.6"/></svg>'''
DATA_URI='data:image/svg+xml;base64,'+base64.b64encode(SVG.encode()).decode()
def logo():return '<img class="brand-logo" alt="scMut" width="36" height="36" src="'+DATA_URI+'">'
def favicon():return '<link rel="icon" type="image/svg+xml" href="'+DATA_URI+'">'
