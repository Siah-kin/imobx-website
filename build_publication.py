"""Build static reading/presentation exports. Not imported by the Telegram bot."""
from pathlib import Path
import html
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import urljoin
from model_guide import build_guide, redirect_stub, new_faq_location, partner_line_html
from archive_gateway import build_gateway, pages_from_pdf
from contact_page import build_contact
from about_page import build_about
from privacy_page import build_privacy
from tour_page import build_tour
from seo import add_seo
from inline_links import add_inline_links
from page_frame import add_ground_line
from responsive_images import add_responsive_images
import commons_story
from project_reference import build_reference, write_manifest, VERSION, REVIEW_DATE, DATE_PT, DATE_EN, LABEL_EN, LABEL_PT
from copy_review import require_review

import markdown
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parent
PREVIEW_ONLY = require_review(ROOT)
INK = '#193d4e'
ACCENT = '#276578'
MUTED = '#596772'
PAPER = '#ffffff'
LINE = '#dae2e6'


def esc(value):
    return html.escape(str(value), quote=True)


def version_label(item, lang):
    """'Version 0.9, 2 November 2026'. Items that were not revised on that date show only their version."""
    word, date = ('Versão', DATE_PT) if lang == 'pt' else ('Version', DATE_EN)
    return f"{word} {item['version']}" + (f', {date}' if item['version'] == VERSION else '')



# Main menu (owner, 26-28 Oct 2026, decisions 9-17): nouns name what is there; the one action is "Take part", which leads
# to the contact page, where the safety note sits before the Telegram group button (owner, 28 Oct).
# Each item has at most four section links, matched to a page heading by its exact English text.
MENU = [
    ('rent-to-own.html', 'Aluguel com compra', 'Rent-to-own', [
        ('rent-to-own.html', 'money', 'Pagamentos mensais', 'Monthly payments', 'What does your monthly payment pay for?'),
        ('rent-to-own.html', 'repairs', 'Reparos', 'Repairs', 'Who handles a repair?'),
        ('rent-to-own.html', 'decisions', 'Decisões dos moradores', "Residents' decisions", 'What do residents decide?'),
        ('rent-to-own.html', 'leaving', 'Saída ou atraso no pagamento', 'Leaving or missed payments', 'What if you can’t pay for a while, or want to leave?'),
    ]),
    ('costs-and-funding.html', 'Custos e recursos', 'Costs and funding', [
        ('costs-and-funding.html', 'first-homes', 'Custo da obra', 'Building costs', 'What does it cost to build a house?'),
        ('costs-and-funding.html', 'money-sources', 'Origem dos recursos', 'Sources of funding', 'Where does the funding come from, and what does it pay first?'),
        ('costs-and-funding.html', 'payment-route', 'Conferência dos pagamentos', 'Payment checks', 'Who checks each payment?'),
        ('costs-and-funding.html', 'reports', 'Relatórios publicados', 'Published reports', 'Where does each real (R$) go?'),
    ]),
    # Owner, 28 Oct: a menu item is a page, and each entry in its list is a section of that page.
    ('project-development.html', 'Desenvolvimento do projeto', 'Project development', [
        ('project-development.html', 'stages', 'Onde estamos agora', 'Where we are now', 'From groundwork to the first houses'),
        ('project-development.html', 'homes', 'Onde a primeira família vai morar', 'Where the first family will live', 'Where will the first family live?'),
        ('properties.html', '', 'Lofts e fotos da obra', 'Lofts and building photos', 'Lofts and building photos'),  # owner, 15 Nov (decision 97): Rafael's building work was in no menu; it sits in page order, after the first family
        ('project-development.html', 'later', 'Depois dos primeiros apartamentos', 'After the first flats', 'What comes after the first flats?'),
        ('project-development.html', 'terms', 'Termos e leis', 'Terms and law', 'What terms and law apply?'),
    ]),
    ('distributed-ledger.html', 'Registro distribuído', 'Distributed ledger', [
        # the rebuilt ledger page (28 Oct) carries its section ids, so these reuse them
        ('distributed-ledger.html', 'layers', 'Privacidade e acesso', 'Privacy and access', 'What changes for my family, and what stays private?'),
        ('distributed-ledger.html', 'request', 'Pedidos e reclamações', 'Requests and complaints',
         'What happens when I ask for a repair or make a complaint?'),
        ('distributed-ledger.html', 'records', 'Quem pode ler o quê', 'Who can read what', 'Who can read my information, and who can read IMOBX’s payments?'),  # owner, 28 Oct: 'records' is too abstract
    ]),
    # Owner, 3 Nov: the token page is a top-level item, visible from every page, between the ledger and governance
    # (the three pillars: Distributed ledger, Self-compounding, Local governance).
    ('self-compounding.html', 'Self-compounding', 'Self-compounding', [
        ('self-compounding.html', 'use', 'Para que serve', 'What it is for', 'What is it for?'),
        ('self-compounding.html', 'meaning', 'O que significa', 'What it means', 'What does self-compounding mean?'),
        ('self-compounding.html', 'fee', 'Para onde vai a taxa', 'Where the fee goes', 'Where does the fee go?'),
        ('self-compounding.html', 'laws', 'As quatro regras', 'The four rules', 'Which four rules govern the community’s funding?'),
    ]),
    # Owner, 28 Oct: Local governance is its own page, ordered from now to later (team, token holders, residents).
    ('governance.html', 'Governança local', 'Local governance', [
        ('governance.html', 'now', 'Quem decide agora', 'Who decides now', 'Who decides now?'),
        ('governance.html', 'deciding', 'O que estamos decidindo', 'What we’re deciding now', 'What are we deciding now?'),
        ('governance.html', 'token-rules', 'Regras dos detentores', 'Rules for holders', 'Who decides about the token?'),  # no 'token' in the menu: it shows on the homepage
        ('governance.html', 'residents', 'Quando as famílias morarem nos apartamentos', 'Once families live in the flats', 'Who decides once families live in the flats?'),
    ]),
    # Owner, 13 Nov (decision 55): About is in the main menu, between the project pages and Resources. It has no section list.
    ('about.html', 'Sobre', 'About', []),
    ('resources.html', 'Documentos', 'Resources', [  # owner, 28 Oct: Documents becomes Resources (the Ideas page joins later)
        # Owner, 29 Oct: one Resources page, documents first, then ideas, people and sources.
        ('resources.html', 'documents', 'Todos os documentos', 'Documents', 'Project documents'),
        ('resources.html', 'our-story', 'Fundadores', 'Founders', 'The founders'),
        ('commons-research.html', '', 'Pesquisa sobre propriedade compartilhada', 'Research on shared ownership', 'Research on shared ownership'),  # owner, 9 Nov: it belongs under Resources
        ('resources.html', 'sources', 'Fontes', 'Sources', 'Our sources'),
    ]),
]
# Pages without their own menu item light up their parent; the lofts page belongs to Project development.
MENU_PARENT = {'properties.html': 'project-development.html', 'self-compounding.html': 'distributed-ledger.html', 'commons-research.html': 'resources.html'}
# Section addresses other pages link to, kept although they left the menu.
EXTRA_ANCHORS = [
    ('index.html', 'onde-estamos', 'Where we are now'),
    ('index.html', 'quem-prepara', 'Who is preparing this'),
    ('reference.html', 'sources', 'Where do the facts come from?'),
    ('reference.html', 'people', 'Who does what, and which roles are still open?'),
]


# Owner, 29 Oct: "no header goes without 1 or 2 lines of paragraph". A line under each heading that would otherwise
# open straight into a drawing, table or list: its purpose or stakes, never a description of the picture.
HEADING_INTROS = {
    'rent-to-own.html': {
        'Who handles a repair?': ('O plano é que cada reparo tenha uma pessoa responsável, um limite de gasto e uma segunda conferência.',
                                  'The plan is that every repair has a responsible person, a spending limit and a second check.'),
        'What do residents decide?': ('Os moradores cuidam juntos da vida comum do bairro. O contrato de cada família é entre ela e a IMOBX.',
                                      'Residents run the shared life of the neighbourhood together. A family’s own agreement is between that family and IMOBX.'),
    },
    'costs-and-funding.html': {
        'Who checks each payment?': ('O plano é que cada pagamento siga este caminho, da família até a construtora. Quem aprova e quem confere está explicado em Governança local.',
                                     'The plan is that every payment follows this route, from the family to the builder. Who approves and who checks is explained under Local governance.'),
        'Where does each real (R$) go?': ('Queremos que quem financia ou mora num bairro da IMOBX possa acompanhar cada real nos nossos relatórios.',
                                          'We aim for anyone who funds or lives in an IMOBX neighbourhood to be able to follow every real in our reports.'),
    },
    'distributed-ledger.html': {
        'Who can read my information, and who can read IMOBX’s payments?': ('Seus vizinhos podem acompanhar o seu pedido de reparo. Uma reclamação só é lida por você e por quem a revisa. Se os pagamentos da IMOBX forem para o registro distribuído, qualquer pessoa poderá lê-los.',
                           'Your neighbours can follow your repair request. A complaint is read only by you and the people who review it. If IMOBX’s payments go on the ledger, anyone can read them.'),
        'How much would go on the ledger?': ('Começamos com contas bancárias e contratos assinados, e decidimos passo a passo quanto mais vai para o registro distribuído.',
                                             'We start with bank accounts and signed agreements, and decide step by step how much more goes on the ledger.'),
    },
    'governance.html': {
        'What are we deciding now?': ('Antes de a primeira família se mudar, estas perguntas precisam de resposta. Você pode ajudar a decidir no grupo.',
                                      'Before the first family moves in, these questions need an answer. You can help settle them in the group.'),
    },
    'why.html': {
        'How big is the problem?': ('Milhões de domicílios no Brasil não têm moradia adequada ou gastam demais da renda com aluguel.',
                                    'Millions of households in Brazil have no suitable home or spend too much of their income on rent.'),
    },
    'contact.html': {
        'Your message, ready to copy': ('Suas respostas acima viram uma mensagem. Copie e cole no grupo.',
                                        'Your answers above become one message. Copy it and paste it in the group.'),
    },
}


def add_heading_intros(root):
    """Insert the intro line right after its heading, matched by the heading's exact English text; skip if a paragraph already follows."""
    for target, intros in HEADING_INTROS.items():
        path = Path(root) / target
        if not path.exists():
            continue
        html_text = path.read_text(encoding='utf-8')
        for heading_en, (pt, en) in intros.items():
            pattern = re.compile(r'(<h2[^>]*data-en="' + re.escape(esc(heading_en)) + r'"[^>]*>.*?</h2>)(?!\s*<p\b)', re.S)
            html_text = pattern.sub(lambda m: m.group(1) + f'<p class="heading-intro" data-pt="{esc(pt)}" data-en="{esc(en)}">{esc(pt)}</p>', html_text, count=1)
        path.write_text(html_text, encoding='utf-8')


def add_menu_anchors(root):
    """Give each heading a menu entry points to its id, matched by its exact English text."""
    wanted = {}
    for _, _, _, entries in MENU:
        for target, anchor, _, _, heading_en in entries:
            if anchor:  # an entry without an anchor opens the page at the top
                wanted.setdefault(target, {})[esc(heading_en)] = anchor
    for target, anchor, heading_en in EXTRA_ANCHORS:
        wanted.setdefault(target, {})[esc(heading_en)] = anchor
    for target, headings in wanted.items():
        path = Path(root) / target
        if not path.exists():
            continue
        text = path.read_text(encoding='utf-8')
        for heading_en, anchor in headings.items():
            if f'id="{anchor}"' in text:
                continue  # the page already has this address (often the section around the heading): reuse it, never duplicate
            text, count = re.subn(r'<h2((?![^>]*\bid=)[^>]*data-en="' + re.escape(heading_en) + r'")',
                                  lambda m: f'<h2 id="{anchor}"' + m.group(1), text, count=1)
        path.write_text(text, encoding='utf-8')


def add_link_lines(root):
    """A link that stands alone on its line (a paragraph or list item that holds nothing else) gets the class link-line,
    so the style sheet gives it a 44 px tap height (audit stage 1, item 7). Links inside a sentence are left alone."""
    only_link = re.compile(r'<(p|li)((?:\s[^>]*)?)>((?:\s*<span id="[^"]*"></span>)*\s*<a\s[^>]*>(?:[^<]|<span[^>]*>[^<]*</span>)*</a>\s*[.,;:]?\s*)</\1>')

    def mark(match):
        tag, attrs, inner = match.groups()
        if 'link-line' in attrs:
            return match.group(0)
        if re.search(r'\sclass="', attrs):
            attrs = re.sub(r'\sclass="([^"]*)"', lambda m: f' class="{m.group(1)} link-line"', attrs, count=1)
        else:
            attrs += ' class="link-line"'
        return f'<{tag}{attrs}>{inner}</{tag}>'

    for path in sorted(Path(root).glob('*.html')):
        text = path.read_text(encoding='utf-8')
        start = text.find('<main')
        end = text.find('</main>')
        if start < 0 or end < 0:
            continue
        body = only_link.sub(mark, text[start:end])
        if body != text[start:end]:
            path.write_text(text[:start] + body + text[end:], encoding='utf-8')


def site_header(lang='pt-BR', current=''):
    """One main menu; each label opens a short list: its page, then up to four sections."""
    portuguese = lang.startswith('pt')
    section = MENU_PARENT.get(current, current)  # the lofts page highlights Project development
    links = ''
    for target, pt, en, entries in [item for item in MENU if item[0] in ('rent-to-own.html', 'costs-and-funding.html', 'project-development.html', 'about.html', 'resources.html')]:
        if not entries:
            active = ' aria-current="page"' if target == current else ''
            links += (f'<div class="nav-item"><a href="{target}" data-pt="{esc(pt)}" data-en="{esc(en)}"{active}>'
                      f'{esc(pt if portuguese else en)}</a></div>')
            continue
        # The label is the button (44px targets, gate rule); its list starts with the page itself, then up to four sections.
        is_current = ' is-current' if target == section else ''
        menu_id = 'sub-' + target.split('.')[0]
        here = ' aria-current="page"' if target == current else ''
        overview = (f'<li class="sub-overview"><a href="{target}"{here}>'
                    f'<span data-pt="Visão geral" data-en="Overview">{"Visão geral" if portuguese else "Overview"}</span></a></li>')
        sub = overview + ''.join(f'<li><a href="{page}{"#" + anchor if anchor else ""}" data-pt="{esc(spt)}" data-en="{esc(sen)}">{esc(spt if portuguese else sen)}</a></li>'
                                 for page, anchor, spt, sen, _ in entries)
        links += (f'<div class="nav-item"><button type="button" class="sub-toggle{is_current}" aria-expanded="false" '
                  f'aria-controls="{menu_id}"><span data-pt="{esc(pt)}" data-en="{esc(en)}">{esc(pt if portuguese else en)}</span>'
                  f'<span class="sub-arrow" aria-hidden="true">▾</span></button>'
                  f'<ul class="sub" id="{menu_id}" hidden>{sub}</ul></div>')
    pillar_data = [
        ('distributed-ledger.html', 'Registro distribuído', 'Distributed ledger', 'Quem pode ler o quê', 'Who can read what', '<rect x="4" y="4" width="16" height="16"/><path d="M4 9h16M4 14h16M9 4v16"/>'),
        ('self-compounding.html', 'Self-compounding', 'Self-compounding', 'Para onde vai a taxa', 'Where the fee goes', '<path d="M12 20V10M12 10c0-4 3-6 7-6 0 4-3 6-7 6zM12 13c0-3-2-5-6-5 0 3 2 5 6 5z"/>'),
        ('governance.html', 'Governança local', 'Local governance', 'Quem decide agora', 'Who decides now', '<circle cx="8" cy="8" r="3"/><circle cx="16" cy="8" r="3"/><path d="M3 19c1-3 3-5 5-5s4 2 5 5M11 19c1-3 3-5 5-5s4 2 5 5"/>'),
    ]
    pillars = ''
    for target, pt, en, desc_pt, desc_en, icon in pillar_data:
        current_attr = ' aria-current="page"' if target == current else ''
        panel_id = 'pillar-' + target.split('.')[0]
        pillars += (f'<div class="pillar-item{" is-current" if target == current else ""}">'
                    f'<a class="pillar-link" href="{target}"{current_attr}><svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>'
                    f'<span><strong data-pt="{esc(pt)}" data-en="{esc(en)}">{esc(pt)}</strong>'
                    f'<small data-pt="{esc(desc_pt)}" data-en="{esc(desc_en)}">{esc(desc_pt)}</small></span></a>'
                    f'<button type="button" class="pillar-toggle" aria-expanded="false" aria-controls="{panel_id}" '
                    f'aria-label="{esc(pt)}" data-aria-pt="{esc(pt)}" data-aria-en="{esc(en)}"><span aria-hidden="true">▾</span></button></div>')
    panels = ''.join(f'<div class="pillar-panel" id="pillar-{target.split(".")[0]}" data-source="{target}" hidden></div>' for target, *_ in pillar_data)
    here = ' aria-current="page"' if current == 'contact.html' else ''
    action = (f'<a class="nav-action option-b-action" href="contact.html" data-pt="Participar" data-en="Take part"{here}>'
              f'{"Participar" if portuguese else "Take part"}</a>')
    # Phone menu (owner, 16 Nov): the open menu is a plain list in three groups, named as in the footer. The names are hidden on a
    # desktop and from screen readers (the destinations carry their own names, and About and Resources come before Our approach in reading order).
    def group(pt, en):
        return f'<p class="menu-group" aria-hidden="true" data-pt="{esc(pt)}" data-en="{esc(en)}">{esc(pt if portuguese else en)}</p>'
    return ('<header class="top site-header option-b"><nav class="wrap site-nav" data-site-nav '
            'aria-label="Principal" data-aria-pt="Principal" data-aria-en="Main">'
            '<a class="wordmark" href="index.html" aria-label="IMOBX"><img class="brand-logo" '
            'src="assets/imobx-logo-light.png" width="94" height="94" alt="IMOBX"></a>'
            '<button type="button" class="menu-toggle" aria-expanded="false" aria-controls="site-links" '
            'data-pt="Menu" data-en="Menu">Menu</button>'
            '<div class="site-links" id="site-links">' + group('Moradia', 'Housing') + '<div class="housing-links">' + links + '</div>'
            + group('Nossa proposta', 'Our approach') + '<div class="pillar-band">' + pillars + '</div><div class="pillar-panels">' + panels + '</div>'
            + group('Mais', 'More') + '<div class="option-b-mobile-action">' + action + '</div></div>'
            '<div class="option-b-right"><div class="lang" role="group" aria-label="Idioma / Language / Taal">'
            f'<button type="button" data-language="pt" aria-pressed="{str(portuguese).lower()}" aria-label="PT, Português brasileiro" lang="pt-BR">PT</button>'
            f'<button type="button" data-language="en" aria-pressed="{str(not portuguese).lower()}" aria-label="EN, English" lang="en">EN</button>'
            '<button type="button" data-language="nl" aria-pressed="false" aria-label="NL, Nederlands" lang="nl">NL</button>'
            '</div>' + action + '</div></nav></header>')


SITE_FOOTER = '<footer class="footer site-footer"><div class="wrap footer-inner"><div class="footer-identity"><a class="footer-brand" href="index.html" aria-label="IMOBX"><img src="assets/imobx-logo-light.png" width="112" height="112" alt="IMOBX"></a><p class="footer-mission" data-pt="De um apartamento a um bairro resiliente" data-en="From a flat to a resilient neighbourhood" data-nl="Van een appartement naar een veerkrachtige buurt">De um apartamento a um bairro resiliente</p></div><nav class="footer-nav" aria-label="IMOBX"><div class="footer-columns"><div class="footer-column"><h2 data-pt="Moradia" data-en="Housing" data-nl="Wonen">Moradia</h2><ul><li><a href="rent-to-own.html" data-pt="Aluguel com compra" data-en="Rent-to-own" data-nl="Huurkoop">Aluguel com compra</a></li><li><a href="costs-and-funding.html" data-pt="Custos e recursos" data-en="Costs and funding" data-nl="Kosten en financiering">Custos e recursos</a></li><li><a href="project-development.html" data-pt="Desenvolvimento do projeto" data-en="Project development" data-nl="Projectontwikkeling">Desenvolvimento do projeto</a></li><li><a href="properties.html" data-pt="Lofts e fotos da obra" data-en="Lofts and building photos" data-nl="Lofts en bouwfoto’s">Lofts e fotos da obra</a></li></ul></div><div class="footer-column"><h2 data-pt="Nossa proposta" data-en="Our approach" data-nl="Onze aanpak">Nossa proposta</h2><ul><li><a href="distributed-ledger.html" data-pt="Registro distribuído" data-en="Distributed ledger" data-nl="Distributed Ledger">Registro distribuído</a></li><li><a href="self-compounding.html" data-pt="Self-compounding" data-en="Self-compounding" data-nl="Self-compounding">Self-compounding</a></li><li><a href="governance.html" data-pt="Governança local" data-en="Local governance" data-nl="Lokaal bestuur">Governança local</a></li></ul></div><div class="footer-column"><h2 data-pt="Mais" data-en="More" data-nl="Meer">Mais</h2><ul><li><a href="about.html" data-pt="Sobre a IMOBX" data-en="About IMOBX" data-nl="Over IMOBX">Sobre a IMOBX</a></li><li><a href="resources.html" data-pt="Documentos" data-en="Resources" data-nl="Bronnen">Documentos</a></li><li><a href="jobs.html" data-pt="Vagas" data-en="Jobs" data-nl="Vacatures">Vagas</a></li><li><a href="contact.html" data-pt="Participar" data-en="Take part" data-nl="Meedoen">Participar</a></li><li><a href="privacy.html" data-pt="Privacidade" data-en="Privacy" data-nl="Privacy">Privacidade</a></li></ul></div></div></nav></div></footer>'


# The frame sheet (16 Nov 2026): header colour, ground line, section bands, spacing, headings; loaded last on every page.
import hashlib as _frame_hash
FRAME_CSS = 'assets/frame.css?v=' + _frame_hash.sha256((Path(__file__).resolve().parent / 'assets' / 'frame.css').read_bytes()).hexdigest()[:10]


def page(title, body, script='', version='0.1', lang='en', title_pt=None, head='', description=None):
    if 'id="main"' not in body:
        body = re.sub(r'<main(?![^>]*\bid=)', '<main id="main"', body, count=1)
    if 'assets/site.js' not in script:
        script += '<script src="assets/site.js" defer></script>'
    description = description or 'IMOBX housing pilot: model, roadmap and project resources.'
    current = {'IMOBX | Proposed Rio housing pilot': 'index.html',
               'IMOBX | Resources': 'resources.html', 'IMOBX | Funding and spending': 'costs-and-funding.html',
               'IMOBX | Roadmap': 'project-development.html', 'IMOBX | IMOBX roadmap': 'project-development.html', 'IMOBX | Project stages': 'project-development.html', 'IMOBX | Blockchain': 'distributed-ledger.html', 'IMOBX | Distributed ledger': 'distributed-ledger.html', 'IMOBX | Project reference': 'reference.html',
               'IMOBX | Renting and buying a home': 'rent-to-own.html',
               'IMOBX | Take part': 'contact.html', 'IMOBX | About': 'about.html', 'IMOBX | Research on shared ownership': 'commons-research.html', 'IMOBX | Local governance': 'governance.html', 'IMOBX | Self-compounding': 'self-compounding.html', 'IMOBX | Ideas behind IMOBX': 'ideas.html', 'IMOBX | The token': 'costs-and-funding.html'}.get(title, '')
    document = f'''<!doctype html>
<html lang="{esc(lang)}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="description" content="{esc(description)}">
<title>{esc(title_pt if lang.startswith('pt') and title_pt else title)}</title><link rel="icon" href="assets/imobx-logo-light.png" type="image/png"><link rel="stylesheet" href="assets/style.css"><link rel="stylesheet" href="assets/brand.css">{script}{head}<link rel="stylesheet" href="{FRAME_CSS}"></head>
<body data-title-pt="{esc(title_pt or title)}" data-title-en="{esc(title)}">
<a href="#main" class="skip" data-pt="Pular para o conteúdo" data-en="Skip to content">{'Pular para o conteúdo' if lang.startswith('pt') else 'Skip to content'}</a>
{site_header(lang, current)}
{body}
{SITE_FOOTER}</body></html>'''
    # Text sources owned by other work (whitepaper, pilot guide, project reference) may still link to the retired faq.html.
    return re.sub(r'href="(faq\.html[^"]*)"', lambda m: 'href="' + new_faq_location(m.group(1)) + '"', document)


# The documents shelf (resources.html). Sweep of 28 Oct 2026 (review A, owner's go-ahead): plain names, no version
# numbers, no editable-text links. 'shelf_*' keys change the shelf only; the gateway pages still use 'pt', 'en' and
# 'description_*'. A 'shelf_description_*' of None leaves the shelf card without a description.
RESOURCE_CATALOG = [
    {'id': 'media-kit', 'pt': 'Media kit IMOBX', 'en': 'IMOBX media kit', 'version': '0.3', 'shelf_title': False,
     'description_pt': 'Logos para fundos claros e escuros, as cores e como usá-los.',
     'description_en': 'Logos for light and dark backgrounds, the colours, and how to use them.',
     'meta_pt': 'Guia em inglês', 'meta_en': 'Guide in English',
     'links': [('media-kit.html','Ver o kit','View kit'), ('media-kit.zip','Baixar kit (ZIP)','Download kit (ZIP)')]},
    {'id': 'whitepaper', 'pt': 'Whitepaper', 'en': 'Whitepaper', 'version': VERSION,
     'shelf_pt': 'A proposta completa (whitepaper)', 'shelf_en': 'The full proposal (whitepaper)',
     'description_pt': 'Modelo de moradia, custos, contratos, fluxo de caixa e decisões em aberto.',
     'description_en': 'Housing model, costs, agreements, cash flow and open decisions.',
     'meta_pt': f'Inglês, rascunho, {DATE_PT}', 'meta_en': f'English, draft, {DATE_EN}',
     'archive': True, 'links': [('whitepaper.pdf','PDF','PDF'), ('whitepaper.md','Texto editável','Editable text')]},
    {'id': 'pitchdeck', 'pt': 'Pitch deck', 'en': 'Pitch deck', 'version': VERSION,
     'shelf_pt': 'Apresentação para parceiros', 'shelf_en': 'Presentation for partners',
     'shelf_description_pt': 'Proposta de moradia para parceiros e financiadores.', 'shelf_description_en': 'Housing proposal for partners and funders.',
     'description_pt': 'Apresentação para parceiros, com notas para quem apresenta.',
     'description_en': 'Partner presentation with presenter notes.',
     'meta_pt': f'12 slides com notas para quem apresenta, inglês, rascunho, {DATE_PT}',
     'meta_en': f'12 slides with speaker notes, English, draft, {DATE_EN}',
     'archive': True, 'links': [('pitchdeck.pdf','PDF','PDF'),
               ('pitchdeck.pptx','PowerPoint','PowerPoint'), ('pitchdeck.md','Texto e notas','Text and notes')]},
    {'id': 'devsheet', 'pt': 'Guia do piloto e da construção', 'en': 'Pilot and building guide', 'version': VERSION,
     'shelf_pt': 'Guia para construir os primeiros apartamentos', 'shelf_en': 'Guide to building the first flats',
     'shelf_description_pt': 'Plantas dos apartamentos, como os moradores participam e as etapas de obra que propomos.',
     'shelf_description_en': 'Flat plans, how residents take part, and the building stages we propose.',
     'description_pt': 'Planos de moradia, participação dos moradores e etapas de desenvolvimento propostas.',
     'description_en': 'Housing plans, resident participation and proposed development stages.',
     'meta_pt': f'Inglês, rascunho, {DATE_PT}', 'meta_en': f'English, draft, {DATE_EN}',
     'archive': True, 'links': [('devsheet.pdf','PDF','PDF'), ('devsheet.md','Texto editável','Editable text')]},
    {'id': 'token-paper', 'pt': 'Documento do token', 'en': 'Token paper', 'version': VERSION,
     'shelf_pt': 'O token: como funciona e para que serve', 'shelf_en': 'The token: how it works and what it is for',
     'shelf_description_pt': 'A taxa de cada negociação, para onde ela vai, as quatro regras e os riscos.',
     'shelf_description_en': 'The fee on each trade, where it goes, the four rules and the risks.',
     'description_pt': 'Como o token funciona, para que serve e quais são os riscos.',
     'description_en': 'How the token works, what it is for and what the risks are.',
     'meta_pt': 'Inglês, rascunho, 9 de novembro de 2026', 'meta_en': 'English, draft, 9 November 2026',
     'archive': True, 'links': [('token-paper.pdf','PDF','PDF'), ('token-paper.md','Texto editável','Editable text')]},
    {'id': 'transparency', 'pt': 'Financiamento e gastos', 'en': 'Funding and spending', 'version': '0.1',
     'description_pt': 'Fontes de financiamento, despesas previstas e como os participantes poderiam conferir as contas.',
     'description_en': 'Funding sources, planned spending and how participants could check the accounts.',
     'meta_pt': 'Português e inglês, planos e fontes',
     'meta_en': 'Portuguese and English, plans and sources',
     'links': [('costs-and-funding.html','Ver a página','View page')]},
]
RESOURCE_CATALOG[-1]['version'] = VERSION
RESOURCE_CATALOG.insert(0, {
    'id': 'housing', 'pt': 'Aluguel e compra da casa', 'en': 'Renting and buying the home', 'version': VERSION,
    'description_pt': 'Como os pagamentos contariam para a compra, quem cuidaria dos reparos e o que os moradores poderiam decidir.',
    'description_en': 'How payments would count towards purchase, who would handle repairs and what residents could decide.',
    'meta_pt': 'Português e inglês, modelo proposto', 'meta_en': 'Portuguese and English, housing plan',
    'links': [('rent-to-own.html', 'Ler a explicação', 'Read the explanation')]
})
RESOURCE_CATALOG.append({
    'id': 'reference', 'pt': 'Quem está por trás da IMOBX e de onde vêm os números',
    'en': 'Who is behind IMOBX, and where our figures come from', 'version': VERSION,
    'description_pt': 'Quem faz o quê, de onde vem cada número e em que pé está o projeto.',
    'description_en': 'Who does what, where each figure comes from, and where the project stands.',
    'meta_pt': f'Português e inglês, {DATE_PT}', 'meta_en': f'Portuguese and English, {DATE_EN}',
    'links': [('reference.html', 'Ler no site', 'Read on this site'),
              ('project-reference-pt.pdf', 'PDF em português', 'Portuguese PDF'),
              ('project-reference-en.pdf', 'PDF em inglês', 'English PDF')]
})


def translated(pt, en, tag='span', attributes=''):
    return f'<{tag} data-pt="{esc(pt)}" data-en="{esc(en)}" {attributes}>{esc(pt)}</{tag}>'


def resource_section(standalone=True):
    """The Documents page (resources.html). Its one caller passes standalone=True."""
    catalog = {item['id']: item for item in RESOURCE_CATALOG}
    document_ids = ('whitepaper', 'pitchdeck', 'devsheet', 'token-paper')

    def card(item, level='h3', labelled_by=None):
        name_pt, name_en = item.get('shelf_pt', item['pt']), item.get('shelf_en', item['en'])
        actions = []
        for target, pt, en in item['links']:
            if target.endswith('.md'):
                continue  # editable text: the ZIP below has it
            download = ' download' if '#' not in target and not target.endswith('.html') else ''
            actions.append(translated(pt, en, 'a', f'href="{esc(target)}" aria-label="{esc(name_pt + ": " + pt)}" data-aria-pt="{esc(name_pt + ": " + pt)}" data-aria-en="{esc(name_en + ": " + en)}"{download}'))
        title = translated(name_pt, name_en, level, f'id="title-{item["id"]}"') if item.get('shelf_title', True) else f'<span id="title-{esc(item["id"])}"></span>'
        description = (item.get('shelf_description_pt', item['description_pt']), item.get('shelf_description_en', item['description_en']))
        return f'''<article class="resource-card" id="resource-{esc(item['id'])}" aria-labelledby="{esc(labelled_by or 'title-' + item['id'])}">
{title}
{translated(*description, 'p') if description[0] else ''}
<p class="resource-meta">{translated(item['meta_pt'], item['meta_en'])}</p>
<div class="resource-actions">{''.join(actions)}</div></article>'''

    body = '<section id="documents"><span id="documentos"></span><span id="resources"></span><span id="recursos"></span>'
    body += translated('Documentos do projeto', 'Project documents', 'h2')
    body += translated('Os principais documentos são rascunhos, em inglês.', 'The main documents are drafts, in English.', 'p')
    body += translated('Os documentos usam a estimativa do Rafael de setembro de 2026 para os cinco primeiros apartamentos. Ela ainda precisa ser confirmada.', 'The documents use Rafael’s September 2026 estimate for the first five flats. It still needs confirmation.', 'p')
    body += '<div class="resource-grid">' + ''.join(card(catalog[key], 'h3') for key in document_ids) + '</div><span id="resource-reference"></span><span id="title-reference"></span>'
    # The token's current description lives on the Self-compounding page (TOKEN_POSITION.md, 2 Nov 2026).
    body += ('<p>' + translated('Para o token da IMOBX, a sua taxa e os quatro V, leia a página',
                                'For the IMOBX token, its fee and its four V’s, read the page') + ' '
             + translated('Self-compounding', 'Self-compounding', 'a', 'href="self-compounding.html"') + '.</p>')
    body += '<section id="media-resources" aria-labelledby="media-resources-title">'
    body += translated('Logos e marca', 'Logos and brand', 'h2', 'id="media-resources-title"')
    body += '<div class="resource-grid">' + card(catalog['media-kit'], labelled_by='media-resources-title') + '</div></section>'
    # citing the reference, and the file versions (moved from the project reference, review C #131, #132, #142)
    cite = '<section id="cite" aria-labelledby="cite-title">'  # citing moves to the foot, next to the versions (owner, 29 Oct)
    cite += translated('Como citar esta referência', 'How to cite this reference', 'h2', 'id="cite-title"')
    date_numeric = '/'.join(reversed(REVIEW_DATE.split('-')))
    cite += translated(f'Para citar: IMOBX, Referência do projeto, v{VERSION}, {date_numeric}, seguido do título da seção e do link.',
                       f'To cite: IMOBX, Project reference, v{VERSION}, {DATE_EN}, then the section title and link.', 'p')
    cite += '<p>' + translated('Versões e identificação dos arquivos', 'File versions and identifiers', 'a', 'href="publication-manifest.json"') + '</p></section>'
    resource_section.cite = cite
    # the "On the website" list copied the menu (review A #32–42): only the page's one action stays; old ids kept
    body += '<section id="website-pages"><span id="website-pages-title"></span>'
    body += '<span id="title-housing"></span><span id="resource-housing"></span><span id="title-transparency"></span><span id="resource-transparency"></span>'
    body += '<div class="resource-more">'
    body += translated('Baixar tudo (ZIP)', 'Download everything (ZIP)', 'a', 'href="imobx-documents.zip" download')
    return body + '</div></section>'


# The homepage is the 25 Oct version (release 2199cf5) restored as the base (owner, 27 Oct), reordered as
# attention, interest, desire, action: home_b.htmlsrc. home_page.py (26–27 Oct) is kept for history only.
import hashlib as _hashlib
_home_css = 'assets/home-b.css?v=' + _hashlib.sha256((ROOT / 'assets' / 'home-b.css').read_bytes()).hexdigest()[:10]
(ROOT / 'index.html').write_text((ROOT / 'home_b.htmlsrc').read_text().replace('assets/home-b.css', _home_css).replace('href="assets/frame.css"', f'href="{FRAME_CSS}"'))

for name in ['index.html', 'properties.html', 'jobs.html']:
    target = ROOT / name
    source, count = re.subn(r'<header class="top(?: site-header)?(?: option-b)?">.*?</header>',
                           lambda _: site_header('pt-BR', name),
                           target.read_text(), count=1, flags=re.S)
    if count != 1:
        raise ValueError(f'Expected one main header in {name}.')
    source, count = re.subn(r'<footer class="footer(?: site-footer)?">.*?</footer>', lambda _: SITE_FOOTER, source, count=1, flags=re.S)
    if count != 1:
        raise ValueError(f'Expected one footer in {name}.')
    source, count = re.subn(r'<p class="partner-line">.*?</p>',
                           lambda _: partner_line_html(name, lambda pair, tag='p', attrs='': translated(*pair, tag, attrs)),
                           source, count=1, flags=re.S)
    # 25 Oct 2026: the partner links live once, in the footer; pages no longer carry their own partner line.
    # The frame sheet (header colour, spacing, headings) loads last on these hand-written pages too.
    if 'assets/frame.css' in source:
        source = re.sub(r'href="assets/frame\.css[^"]*"', f'href="{FRAME_CSS}"', source)
    else:
        source = source.replace('</head>', f'<link rel="stylesheet" href="{FRAME_CSS}"></head>', 1)
    target.write_text(source)


language_controls = ''  # The shared header contains the single language control.
build_guide(ROOT, page, translated, esc, language_controls)
build_reference(ROOT, page, translated, esc)
build_contact(ROOT, page, translated, esc, VERSION)
build_about(ROOT, page, translated, esc)
build_privacy(ROOT, page, translated, esc)
build_tour(ROOT, page, VERSION)
# Resources as one page (owner, 29 Oct): the documents first, then the ideas behind IMOBX, who does what, and the sources.
_res_nav = ('<nav class="on-this-page" aria-label="On this page">' + translated('Nesta página', 'On this page', 'p') + '<ol>'
            + ''.join('<li>' + translated(pt, en, 'a', f'href="#{a}"') + '</li>' for pt, en, a in
                      [('Documentos', 'Documents', 'documents'), ('Fundadores', 'Founders', 'our-story'),
                       ('Princípios', 'Principles', 'check'), ('Modelos de moradia', 'Housing models', 'studied'),
                       ('Pesquisa', 'Research', 'commons-research'), ('Fontes', 'Sources', 'sources')])
            + '</ol></nav>')
(ROOT / 'resources.html').write_text(page('IMOBX | Resources',
    '<main class="paper guide-paper band-page resources-page" id="main">' + language_controls
    + translated('Documentos e fontes da IMOBX', 'Resources: IMOBX documents and sources', 'h1')
    + translated('Leia o plano completo: a proposta, a apresentação para parceiros e o guia de construção, com as fontes dos principais números do site.',
                 'Read the full plan: the proposal, the presentation for partners and the building guide, with the sources for the main figures on this site.', 'p', 'class="guide-lead"') + _res_nav
    + resource_section(standalone=True) + '</section>'
    + build_guide.ideas_html + commons_story.introduction(translated)
    + re.sub(r'<section id="people">.*?</section>', '<span id="people"></span>', build_reference.fragment, count=1, flags=re.S).replace(translated('Fontes das pesquisas e dos números.', 'Sources for the research and figures.', 'p'), '')  # owner, 29 Oct: 'remove this'
    + build_guide.ideas_close
    + partner_line_html('resources.html', lambda pair, tag='p', attrs='': translated(*pair, tag, attrs)) + '</main>',
    build_guide.ideas_head + '<script src="assets/site.js" defer></script>', version=VERSION, lang='pt-BR', title_pt='IMOBX | Documentos'))


(ROOT / 'commons-research.html').write_text(page('IMOBX | Research on shared ownership',
    commons_story.article(translated),
    '<script src="assets/site.js" defer></script>', version=VERSION, lang='pt-BR',
    title_pt='IMOBX | Pesquisa sobre propriedade compartilhada'))


def _moved(title, heading, default_hash):
    """An old page now inside Resources: keeps every old #address (owner, 29 Oct)."""
    target = 'resources.html' + default_hash
    script = ('<script>(function(){var t="resources.html"+(location.hash||' + json.dumps(default_hash) + ');'
              'var a=document.getElementById("moved-link");if(a)a.href=t;location.replace(t);})();</script>')
    # Like the four renamed addresses: it asks search engines to leave the old address out and names the official one.
    stub = redirect_stub(title, heading, target, 'Open the current version')
    stub = stub.replace('</title>', '</title><meta name="robots" content="noindex"><link rel="canonical" href="https://imobx.org/resources.html">', 1)
    return stub.replace(
        f'<meta http-equiv="refresh" content="0;url={target}">', f'<noscript><meta http-equiv="refresh" content="0;url={target}"></noscript>').replace('</body>', script + '</body>')


(ROOT / 'reference.html').write_text(_moved('IMOBX | Fontes', 'Fontes', '#sources'))
(ROOT / 'ideas.html').write_text(_moved('IMOBX | Ideias por trás da IMOBX', 'Ideias por trás da IMOBX', '#ideas'))
kit_html = markdown.markdown((ROOT / 'media-kit.md').read_text(), extensions=['tables', 'toc'])
logo_previews = '''<div class="media-logo-grid"><figure class="media-logo light">
<img src="assets/imobx-logo-light.png" width="400" height="400" alt="IMOBX logo on a white background">
<figcaption><a href="assets/imobx-logo-light.png" download>Light logo, PNG</a></figcaption></figure>
<figure class="media-logo light"><img src="assets/imobx-logo-light.png" width="400" height="400" alt="Existing IMOBX house symbol and wordmark">
<figcaption>Original IMOBX identity, white website and document backgrounds</figcaption></figure></div>'''
kit_html = kit_html.replace('<h2', logo_previews + '<h2', 1)
# The brand guide (DESIGN.md) is a section of the media kit; design.html is a redirect stub.
brand_html = markdown.markdown((ROOT / 'DESIGN.md').read_text(), extensions=['tables', 'toc'])
brand_html = re.sub(r'<(/?)h2\b', r'<\1h4', brand_html)
brand_html = re.sub(r'<(/?)h1\b', r'<\1h3', brand_html)
brand_section = ('<section id="brand-guide"><h2>Brand guide</h2>'
                 '<p><a href="DESIGN.md" download>Download design guidelines</a></p>' + brand_html + '</section>')
(ROOT / 'media-kit.html').write_text(page('IMOBX | Media kit',
    '<main class="paper"><p><a href="media-kit.zip" download>Download media kit ZIP</a>, '
    '<a href="media-kit.md" download>Editable guide</a>, <a href="brand-colors.json" download>Brand colours (JSON)</a>, '
    '<a href="#brand-guide">Brand guide</a></p>' + kit_html + brand_section + '</main>', version='0.3'))
# Like the other old addresses: it asks search engines to leave the old address out and names the official one.
(ROOT / 'design.html').write_text(redirect_stub(
    'IMOBX | Design guidelines', 'Design guidelines', 'media-kit.html#brand-guide', 'Open the current version').replace(
    '</title>', '</title><meta name="robots" content="noindex"><link rel="canonical" href="https://imobx.org/media-kit.html">', 1))


# The whitepaper, pilot guide and deck are English downloads. Their web addresses are download pages that keep every
# old section link; a full build rebuilds the documents and points each section at its page in the new PDF.
paper_html = markdown.markdown((ROOT / 'whitepaper.md').read_text(), extensions=['tables', 'toc'])
devsheet_html = markdown.markdown((ROOT / 'devsheet.md').read_text(), extensions=['tables', 'toc'])
deck = json.loads((ROOT / 'pitchdeck.json').read_text())
deck_md = [f"# {deck['title']}", deck['subtitle'], f"**{deck['status']}**", '']
for number, item in enumerate(deck['slides'], 1):
    deck_md += [f"## {number}. {item['title']}", item['lead'], '', *('- '+b for b in item['bullets']), '',
                *(f"Source: [{x['label']}]({x['url']}). {x['effect']}" for x in item.get('sources', [])),
                '**Presenter notes:** '+item['notes'], '']
(ROOT / 'pitchdeck.md').write_text('\n\n'.join(deck_md) + '\n')
catalog = {item['id']: item for item in RESOURCE_CATALOG}
GATEWAYS = [('whitepaper', 'IMOBX | Whitepaper'), ('devsheet', 'IMOBX | Pilot and building guide'), ('pitchdeck', 'IMOBX | Pitch deck')]
for doc, doc_title in GATEWAYS:
    sections = pages_from_pdf(ROOT, doc) if (ROOT / f'{doc}.pdf').is_file() else None
    build_gateway(ROOT, page, translated, esc, catalog[doc], doc, doc_title, sections)

if PREVIEW_ONLY:
    from add_dutch import add_dutch  # the preview gets its Dutch too; a full build adds it again after the exports
    add_menu_anchors(ROOT); add_heading_intros(ROOT); add_link_lines(ROOT)
    add_inline_links(ROOT)
    add_ground_line(ROOT)
    add_seo(ROOT)
    add_dutch(ROOT)
    add_responsive_images(ROOT)
    print('Rendered local HTML for editorial and browser review. Existing exports are unchanged.')
    raise SystemExit(0)

# Fonts are local system fonts, not external requests from the website.
font_candidates = [
    ('/System/Library/Fonts/Supplemental/Arial.ttf', '/System/Library/Fonts/Supplemental/Arial Bold.ttf'),
    ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'),
]
FONT, BOLD = 'Helvetica', 'Helvetica-Bold'
for normal, bold in font_candidates:
    if Path(normal).is_file() and Path(bold).is_file():
        pdfmetrics.registerFont(TTFont('ImobxSans', normal))
        pdfmetrics.registerFont(TTFont('ImobxBold', bold))
        pdfmetrics.registerFontFamily('ImobxSans', normal='ImobxSans', bold='ImobxBold',
                                      italic='ImobxSans', boldItalic='ImobxBold')
        FONT, BOLD = 'ImobxSans', 'ImobxBold'
        break

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name='PaperBody', fontName=FONT, fontSize=10, leading=15, spaceAfter=10, textColor=colors.HexColor(INK)))
styles.add(ParagraphStyle(name='PaperTitle', fontName=BOLD, fontSize=38, leading=43, spaceAfter=15, textColor=colors.HexColor(INK)))
styles.add(ParagraphStyle(name='PaperHeading', fontName=BOLD, fontSize=16, leading=21, spaceBefore=17, spaceAfter=10, keepWithNext=True, textColor=colors.HexColor(INK)))
styles.add(ParagraphStyle(name='PaperCell', parent=styles['PaperBody'], fontSize=8.5, leading=12, spaceAfter=0))
styles.add(ParagraphStyle(name='SpecBody', parent=styles['PaperBody'], fontSize=9.5, leading=13, spaceAfter=7))
styles.add(ParagraphStyle(name='SpecTitle', parent=styles['PaperTitle'], fontSize=32, leading=36, spaceAfter=10))
styles.add(ParagraphStyle(name='SpecHeading', parent=styles['PaperHeading'], fontSize=14, leading=18, spaceBefore=10, spaceAfter=8))
styles.add(ParagraphStyle(name='SpecCell', parent=styles['PaperCell'], fontSize=8.5, leading=11))


def inline(element):
    value = ET.tostring(element, encoding='unicode', method='html')
    value = re.sub(r'^<[^>]+>|</[^>]+>$', '', value.strip())
    value = re.sub(r'href="([^"]+)"', lambda m: 'href="' + urljoin('https://imobx.org/', m[1]) + '"', value)
    return value.replace('<strong>', '<b>').replace('</strong>', '</b>').replace('<em>', '<i>').replace('</em>', '</i>')


def article_story(document_html, compact=False):
    story = []
    style_prefix = 'Spec' if compact else 'Paper'
    for element in ET.fromstring('<root>' + document_html + '</root>'):
        if element.tag == 'h1':
            if element.text == 'IMOBX':
                logo_size = 50 if compact else 84
                logo = Image(str(ROOT / 'assets/imobx-logo-light.png'), width=logo_size, height=logo_size)
                logo.hAlign = 'LEFT'
                story.append(logo)
                story.append(Spacer(1, 4 if compact else 8))
            else:
                story.append(Paragraph(inline(element), styles[style_prefix + 'Title']))
        elif element.tag in ('h2', 'h3'):
            story.append(Paragraph(inline(element), styles[style_prefix + 'Heading']))
        elif element.tag == 'p':
            story.append(Paragraph(inline(element), styles[style_prefix + 'Body']))
        elif element.tag == 'div' and element.get('class') == 'pagebreak':
            story.append(PageBreak())
        elif element.tag in ('ul', 'ol'):
            for number, item in enumerate(element, 1):
                list_prefix = f'{number}. ' if element.tag == 'ol' else '• '
                story.append(Paragraph(list_prefix + inline(item), styles[style_prefix + 'Body']))
        elif element.tag == 'table':
            rows = [[Paragraph(inline(cell), styles[style_prefix + 'Cell']) for cell in row] for row in element.iter('tr')]
            width = 468
            columns = len(rows[0])
            widths = [width * .38] + [width * .62 / (columns - 1)] * (columns - 1)
            table = Table(rows, colWidths=widths, repeatRows=1, hAlign='LEFT')
            table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8f4f8')),
                ('GRID',(0,0),(-1,-1),.4,colors.HexColor(LINE)),('VALIGN',(0,0),(-1,-1),'TOP'),
                ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),
                ('TOPPADDING',(0,0),(-1,-1),5 if compact else 7),('BOTTOMPADDING',(0,0),(-1,-1),5 if compact else 7)]))
            story.extend([table, Spacer(1,8 if compact else 12)])
    return story


def paper_footer(c, doc):
    c.setFillColor(colors.white)
    c.rect(0, 0, 594, 842, fill=1, stroke=0)
    c.setStrokeColor(colors.HexColor(LINE))
    c.line(63, 46, 531, 46)
    c.setFont(FONT,8)
    c.setFillColor(colors.HexColor(MUTED))
    c.drawString(63,31,doc.imobx_label)
    c.drawRightString(531,31,str(doc.page))


for name, content, label, title in [
    ('whitepaper', paper_html, f'IMOBX / PROJECT PROPOSAL / {LABEL_EN}', 'IMOBX project paper v' + VERSION),
    ('devsheet', devsheet_html, f'IMOBX / PILOT AND BUILDING GUIDE / {LABEL_EN}', 'IMOBX pilot and building guide v' + VERSION),
    ('token-paper', markdown.markdown((ROOT / 'token-paper.md').read_text(), extensions=['tables']), 'IMOBX / TOKEN PAPER / DRAFT 9 NOVEMBER 2026', 'IMOBX token paper, draft 9 November 2026'),
    *[(f'project-reference-{lang}', markdown.markdown((ROOT / f'project-reference-{lang}.md').read_text(), extensions=['tables']),
       f'IMOBX / {lang.upper()} / {LABEL_PT if lang == "pt" else LABEL_EN}', f'IMOBX project reference / {lang.upper()} / v{VERSION}')
      for lang in ['pt', 'en']],
]:
    document = SimpleDocTemplate(str(ROOT / (name + '.pdf')), pagesize=(594,842), rightMargin=63, leftMargin=63,
                                 topMargin=55,bottomMargin=62,title=title,author='IMOBX draft')
    document.imobx_label = label
    document.build(article_story(content, compact=(name == 'devsheet')),onFirstPage=paper_footer,onLaterPages=paper_footer)

# Editable 16:9 PowerPoint with speaker notes.
presentation = Presentation()
presentation.slide_width = Inches(13.333)
presentation.slide_height = Inches(7.5)
presentation.core_properties.title = 'IMOBX | Partner discussion draft'
presentation.core_properties.subject = 'Proposed Rio rent-to-own housing pilot'


def ppt_text(slide, text, x, y, width, height, size, color=INK, bold=False, family='Arial'):
    box = slide.shapes.add_textbox(Inches(x),Inches(y),Inches(width),Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_top = tf.margin_bottom = 0
    tf.margin_left = tf.margin_right = 0
    paragraph = tf.paragraphs[0]
    paragraph.text = text
    paragraph.font.name = family
    paragraph.font.size = Pt(size)
    paragraph.font.bold = bold
    paragraph.font.color.rgb = RGBColor.from_string(color.lstrip('#'))
    return box


pdf = canvas.Canvas(str(ROOT / 'pitchdeck.pdf'),pagesize=(13.333*inch,7.5*inch))
pdf.setTitle('IMOBX | Partner discussion draft')


def pdf_text(text, x, top, width, size, color=INK, bold=False, limit=None):
    style = ParagraphStyle('Slide',fontName=BOLD if bold else FONT,fontSize=size,leading=size*1.2,
                           textColor=colors.HexColor(color),alignment=TA_LEFT)
    paragraph = Paragraph(esc(text),style)
    _, height = paragraph.wrap(width*inch, 700)
    if limit and height > limit*inch:
        raise ValueError(f'Slide text exceeds its area ({height:.1f} pt): {text}')
    paragraph.drawOn(pdf,x*inch,7.5*inch-top*inch-height)


for number, item in enumerate(deck['slides'],1):
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = RGBColor.from_string(PAPER.lstrip('#'))
    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(.65),Inches(.62),Inches(.07),Inches(.2))
    accent.fill.solid(); accent.fill.fore_color.rgb=RGBColor.from_string(ACCENT.lstrip('#')); accent.line.fill.background()
    slide.shapes.add_picture(str(ROOT / 'assets/imobx-logo-light.png'), Inches(11.6), Inches(.08), width=Inches(.95), height=Inches(.95))
    ppt_text(slide,item['title'],.8,1.17,11.7,1.7,40,INK,False,'Arial')
    ppt_text(slide,item['lead'],.82,3.03,11.6,1.0,21,MUTED)
    for row, bullet in enumerate(item['bullets']):
        ppt_text(slide,'0'+str(row+1),.82,4.25+row*.73,.42,.35,11,ACCENT,True)
        ppt_text(slide,bullet,1.35,4.2+row*.73,11,.65,18)
    for line, src in enumerate(item.get('sources', [])):
        ppt_text(slide,f"Source: {src['label']}. {src['effect']}",.82,6.3+line*.3,11.6,.28,11,MUTED)
    ppt_text(slide,f'IMOBX / PARTNER DISCUSSION DRAFT / {LABEL_EN}',.82,7.04,10,.2,9,MUTED)
    ppt_text(slide,f'{number:02d} / {len(deck["slides"]):02d}',11.6,7.04,1,.2,9,MUTED)
    slide.notes_slide.notes_text_frame.text = item['notes'] + f'\n\nSources and factual limits: companion whitepaper v{VERSION} and reference.html.'
    pdf.setFillColor(colors.HexColor(PAPER)); pdf.rect(0,0,13.333*inch,7.5*inch,fill=1,stroke=0)
    pdf.drawImage(str(ROOT / 'assets/imobx-logo-light.png'),11.6*inch,6.47*inch,width=.95*inch,height=.95*inch)
    pdf_text(item['title'],.82,1.18,11.7,40,limit=1.7)
    pdf_text(item['lead'],.82,3.03,11.6,21,MUTED,limit=1.0)
    for row, bullet in enumerate(item['bullets']):
        pdf_text('0'+str(row+1),.82,4.25+row*.73,.42,11,ACCENT,True)
        pdf_text(bullet,1.35,4.2+row*.73,11,18,limit=.65)
    for line, src in enumerate(item.get('sources', [])):
        pdf_text(f"Source: {src['label']}. {src['effect']}",.82,6.3+line*.3,11.6,11,MUTED,limit=.3)
    pdf_text(f'IMOBX / PARTNER DISCUSSION DRAFT / {LABEL_EN}',.82,7.04,10,9,MUTED)
    pdf_text(f'{number:02d} / {len(deck["slides"]):02d}',11.6,7.04,1,9,MUTED)
    pdf.showPage()
presentation.save(ROOT / 'pitchdeck.pptx')
pdf.save()
# Each old section address now points at its page in the rebuilt PDF.
for doc, doc_title in GATEWAYS:
    build_gateway(ROOT, page, translated, esc, catalog[doc], doc, doc_title, pages_from_pdf(ROOT, doc))
# Dutch beside Portuguese and English (owner, 26 Oct 2026); the gate fails while any string lacks Dutch.
from add_dutch import add_dutch
add_menu_anchors(ROOT); add_heading_intros(ROOT); add_link_lines(ROOT)
add_inline_links(ROOT)
add_ground_line(ROOT)
add_seo(ROOT)
add_dutch(ROOT)
add_responsive_images(ROOT)


def archive(name, paths, introduction):
    with zipfile.ZipFile(ROOT / name, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('READ-ME.txt', introduction)
        for path in dict.fromkeys(paths):
            bundle.write(ROOT / path, path)


logo_paths = ['assets/imobx-logo-light.png', 'assets/imobx-logo-dark.jpg', 'assets/imobx-logo-light-source.webp']
archive('media-kit.zip', ['media-kit.md', 'brand-colors.json', 'DESIGN.md'] + logo_paths,
        'IMOBX media kit v0.3 / 13 November 2026\nLogo artwork, colours, image sources and project descriptions.\nRead media-kit.md for the project status and available assets.\n')
# The manifest sits between the two archives: media-kit.zip must be built before its hash is taken, and
# imobx-documents.zip must carry the final manifest. imobx-documents.zip is not listed, because it contains the manifest.
write_manifest(ROOT)
archive('imobx-documents.zip', ['whitepaper.pdf', 'whitepaper.md', 'pitchdeck.pdf', 'pitchdeck.pptx',
        'pitchdeck.md', 'pitchdeck.json', 'devsheet.pdf', 'devsheet.md', 'token-paper.pdf', 'token-paper.md', 'project-development.html', 'costs-and-funding.html', 'model-guide.json',
        'project-reference.json', 'project-reference-pt.md', 'project-reference-en.md', 'publication-manifest.json', 'contact-routes.json',
        'project-reference-pt.pdf', 'project-reference-en.pdf', 'media-kit.md', 'media-kit.zip', 'brand-colors.json', 'DESIGN.md']
        + sorted(str(p.relative_to(ROOT)) for p in ROOT.glob('*.html'))
        + sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'research').rglob('*.html'))
        + sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'assets').rglob('*') if p.is_file()),
        f'IMOBX document collection / {LABEL_EN}\nStart with reference.html or project-reference-pt.pdf for status, sources and the manuscript chapter map.\nThe project is in preparation. These documents do not offer an investment.\nThe paper, deck and working guide are English drafts. The project reference, roadmap, questions and funding page are Portuguese/English.\nThe bundle includes the website HTML and assets. External sources require an internet connection.\n')
print('Built document exports, on-page resources, the resources page, media kit and download archives.')
