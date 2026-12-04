"""Shared reportlab helpers for the synthetic Kit test modules.

All three books are ORIGINAL test content written for Kit's development. Nothing here is
copied or paraphrased from a published adventure.
"""
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (BaseDocTemplate, Paragraph, Spacer, Table, TableStyle)

FOOTER = '© Synthetic Test Press — not for distribution'


class TrackingDoc(BaseDocTemplate):
    """Records the page on which every anchored flowable lands (for the answer keys)."""

    def __init__(self, *args, **kwargs):
        BaseDocTemplate.__init__(self, *args, **kwargs)
        self.anchors = {}

    def afterFlowable(self, flowable):
        for key in getattr(flowable, 'kit_anchors', ()):
            self.anchors.setdefault(key, self.page)


def anchor(flowable, *keys):
    existing = list(getattr(flowable, 'kit_anchors', ()))
    flowable.kit_anchors = existing + [k for k in keys if k]
    if flowable.kit_anchors and not getattr(flowable, '_kit_split_wrapped', False):
        original = flowable.split

        def split(aw, ah):
            parts = original(aw, ah)
            if parts:  # the first fragment is where the anchored text starts
                anchor(parts[0], *flowable.kit_anchors)
            return parts
        flowable.split = split
        flowable._kit_split_wrapped = True
    return flowable


def esc(text):
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def fmt(text):
    """Escape plain text but allow a tiny markup: **bold** and _italic_ are NOT used;
    callers pass reportlab mini-HTML directly. This helper only fixes bare ampersands."""
    return text.replace(' & ', ' &amp; ')


def statblock_flowables(sb, styles, width, rule_color, anchor_keys=()):
    """A creature in the standard 5e stat-block order."""
    out = []
    name = Paragraph(sb['name'], styles['sb_name'])
    anchor(name, *anchor_keys)
    out.append(name)
    out.append(Paragraph('<i>%s</i>' % sb['type'], styles['sb_body']))
    out.append(_rule(width, rule_color))
    for label in ('Armor Class', 'Hit Points', 'Speed'):
        out.append(Paragraph('<b>%s</b> %s' % (label, sb[label]), styles['sb_body']))
    out.append(_rule(width, rule_color))
    heads = ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA']
    vals = [sb['abilities'][h] for h in heads]
    t = Table([[Paragraph('<b>%s</b>' % h, styles['sb_center']) for h in heads],
               [Paragraph(v, styles['sb_center']) for v in vals]],
              colWidths=[width / 6.0] * 6)
    t.setStyle(TableStyle([('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                           ('TOPPADDING', (0, 0), (-1, -1), 1), ('BOTTOMPADDING', (0, 0), (-1, -1), 1)]))
    out.append(t)
    out.append(_rule(width, rule_color))
    for label, value in sb['details']:
        out.append(Paragraph('<b>%s</b> %s' % (label, value), styles['sb_body']))
    out.append(_rule(width, rule_color))
    for tname, ttext in sb['traits']:
        out.append(Paragraph('<b><i>%s.</i></b> %s' % (tname, ttext), styles['sb_body']))
    out.append(Paragraph('Actions', styles['sb_section']))
    for aname, atext in sb['actions']:
        out.append(Paragraph('<b><i>%s.</i></b> %s' % (aname, atext), styles['sb_body']))
    return out


def _rule(width, color):
    t = Table([['']], colWidths=[width], rowHeights=[2])
    t.setStyle(TableStyle([('LINEBELOW', (0, 0), (-1, -1), 1.2, color),
                           ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0)]))
    return t


class WholeTable(Table):
    """A box that moves to the next frame instead of splitting (keeps its page anchor)."""

    def split(self, availWidth, availHeight):
        return []


def shaded_box(paragraphs, width, fill, border=None, pad=8):
    t = WholeTable([[p] for p in paragraphs], colWidths=[width])
    style = [('BACKGROUND', (0, 0), (-1, -1), fill),
             ('LEFTPADDING', (0, 0), (-1, -1), pad), ('RIGHTPADDING', (0, 0), (-1, -1), pad),
             ('TOPPADDING', (0, 0), (-1, -1), 3), ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
             ('TOPPADDING', (0, 0), (-1, 0), pad), ('BOTTOMPADDING', (0, -1), (-1, -1), pad)]
    if border is not None:
        style.append(('BOX', (0, 0), (-1, -1), 0.8, border))
    t.setStyle(TableStyle(style))
    return t


def ruled_box(paragraphs, width, rule_color, pad=8):
    """Read-aloud marked by a heavy rule down the left edge and no fill (Book C)."""
    t = WholeTable([[p] for p in paragraphs], colWidths=[width])
    t.setStyle(TableStyle([('LINEBEFORE', (0, 0), (0, -1), 3, rule_color),
                           ('LEFTPADDING', (0, 0), (-1, -1), pad + 2), ('RIGHTPADDING', (0, 0), (-1, -1), pad),
                           ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]))
    return t


def bullet_list(items, style):
    return [Paragraph('<font name="Symbol">\u2022</font> ' + item, style) for item in items]


def para_style(name, **kw):
    base = dict(fontName='Times-Roman', fontSize=10, leading=12.5, alignment=TA_LEFT, spaceAfter=5)
    base.update(kw)
    return ParagraphStyle(name, **base)


CENTER = TA_CENTER
__all__ = ['WholeTable', 'TrackingDoc', 'anchor', 'esc', 'statblock_flowables', 'shaded_box', 'ruled_box', 'bullet_list',
           'para_style', 'FOOTER', 'CENTER', 'Paragraph', 'Spacer', 'Table', 'TableStyle', 'colors']
