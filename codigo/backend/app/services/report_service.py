"""Technical PDF composed from the saved analysis."""
from html import escape
from io import BytesIO

from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.investigation_pdf import AMBER, INK, LINE, MUTED, PALE, TEAL, date_label, draw_eye
from app.services.report_tls import tls_report_lines
from app.services.report_headers import header_report_lines
from app.services.report_http import cookie_report_lines, http_report_lines
from app.services.scan_explanations import scan_checks
from app.services.scan_service import saved_explanations, stored_scan_details


PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 48
CONTENT_WIDTH = PAGE_WIDTH - MARGIN * 2 - 12
RED = HexColor("#a02534")
LIGHT = HexColor("#f5f8fa")
RISK = {"good": "Boa", "medium": "Média", "weak": "Fraca ou incompleta",
        "low": "Baixa", "high": "Elevada", "critical": "Crítica"}
SEVERITIES = {
    "critical": ("Crítica", RED), "high": ("Elevada", RED), "medium": ("Moderada", AMBER),
    "low": ("Baixa", TEAL), "info": ("Informativa", MUTED),
}
SEVERITY_ORDER = {severity: index for index, severity in enumerate(SEVERITIES)}
AREAS = {
    "dns": "DNS", "tls": "HTTPS e certificados", "http": "HTTP", "headers": "Cabeçalhos",
    "cookies": "Cookies", "public_files": "Ficheiros públicos", "general": "Geral",
}

BASE = ParagraphStyle("scan-body", fontName="Helvetica", fontSize=9.5, leading=14,
                      textColor=INK, splitLongWords=True)
STYLES = {
    "body": BASE,
    "small": ParagraphStyle("scan-small", parent=BASE, fontSize=8, leading=12, textColor=MUTED),
    "label": ParagraphStyle("scan-label", parent=BASE, fontName="Helvetica-Bold",
                            fontSize=8, leading=12, textColor=TEAL),
    "title": ParagraphStyle("scan-title", parent=BASE, fontName="Helvetica-Bold",
                            fontSize=27, leading=32, spaceBefore=5, spaceAfter=7),
    "heading": ParagraphStyle("scan-heading", parent=BASE, fontName="Helvetica-Bold",
                              fontSize=14, leading=19, spaceBefore=16, spaceAfter=7, keepWithNext=True),
    "item": ParagraphStyle("scan-item", parent=BASE, fontName="Helvetica-Bold",
                           fontSize=10.4, leading=14, spaceBefore=3, spaceAfter=3),
    "metric": ParagraphStyle("scan-metric", parent=BASE, fontName="Helvetica-Bold",
                             fontSize=18, leading=24),
}
TABLE_HEADING = ParagraphStyle("scan-table-heading", parent=STYLES["heading"], keepWithNext=False)


def _p(text, style="body"):
    return Paragraph(escape(str(text)), STYLES[style])


def _page(canvas, doc):
    canvas.saveState()
    draw_eye(canvas, MARGIN, PAGE_HEIGHT - 61, .65)
    canvas.setFillColor(INK)
    canvas.setFont("Helvetica-Bold", 15)
    canvas.drawString(MARGIN + 47, PAGE_HEIGHT - 43, "WebSecAI")
    canvas.setFillColor(TEAL)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 46, "ANÁLISE TÉCNICA")
    canvas.setStrokeColor(LINE)
    canvas.line(MARGIN, PAGE_HEIGHT - 74, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 74)
    canvas.line(MARGIN, 43, PAGE_WIDTH - MARGIN, 43)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(MARGIN, 28, "WebSecAI  /  Postura técnica observada")
    canvas.drawRightString(PAGE_WIDTH - MARGIN, 28, f"Página {doc.page}")
    canvas.restoreState()


def _overview(scan, alert_count, explanations):
    width = CONTENT_WIDTH / 3
    bar_width = width - 25
    score_bar = Drawing(bar_width, 5)
    score_bar.add(Rect(0, 0, bar_width, 4, strokeColor=None, fillColor=LINE))
    filled = bar_width * min(max(scan.score, 0), 100) / 100
    score_bar.add(Rect(0, 0, filled, 4, strokeColor=None, fillColor=TEAL))
    data = [[
        [_p("ÍNDICE DE POSTURA", "label"), _p(f"{scan.score} / 100", "metric"),
         _p(RISK.get(scan.risk_level, "Por classificar"), "small"), Spacer(1, 5), score_bar],
        [_p("ALERTAS TÉCNICOS", "label"), _p(alert_count, "metric"), _p("Regras da aplicação", "small")],
        [_p("EXPLICAÇÕES DA IA", "label"), _p("Guardadas" if explanations else "Sem registo", "metric"),
         _p(f"{len(explanations.items)} verificações explicadas" if explanations else "Análise técnica guardada", "small")],
    ]]
    table = Table(data, colWidths=[width] * 3, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("INNERGRID", (0, 0), (-1, -1), 1.5, LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    return table


def _evidence_table(checks):
    rows = [[_p("Área", "label"), _p("Verificação", "label"), _p("Resultado observado", "label")]]
    for check in checks:
        area = check["check_id"].split(".", 1)[0]
        rows.append([_p(AREAS[area], "small"), _p(check["label"]), _p(check["observation"])])
    table = Table(rows, colWidths=[104, CONTENT_WIDTH - 222, 118], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [LIGHT, HexColor("#ffffff")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), .7, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def _finding(finding):
    label, color = SEVERITIES.get(finding.severity, ("Por classificar", MUTED))
    meta = ParagraphStyle("scan-severity", parent=STYLES["label"], textColor=color)
    area = AREAS.get(finding.category, finding.category)
    return KeepTogether([
        Paragraph(escape(f"{label.upper()}  /  {area}"), meta),
        _p(finding.title, "item"),
        _p(finding.description),
        Paragraph(f"<b>Ação sugerida</b><br/>{escape(finding.recommendation)}", BASE),
        Spacer(1, 10),
    ])


def generate_scan_pdf(scan, findings) -> bytes:
    details = stored_scan_details(scan)
    explanations = saved_explanations(details)
    checks = scan_checks(details)
    ordered_findings = sorted(findings, key=lambda finding: SEVERITY_ORDER.get(finding.severity, 99))
    alert_count = sum(finding.severity != "info" for finding in ordered_findings)

    story = [
        _p("RELATÓRIO DE ANÁLISE TÉCNICA", "label"),
        _p(scan.domain, "title"),
        _p(scan.url, "small"),
        _p(f"Recolha de {date_label(scan.created_at)}  /  Análise #{scan.id}", "small"),
        Spacer(1, 12),
        _overview(scan, alert_count, explanations),
        _p("Resumo", "heading"),
        _p(scan.summary or "Sem resumo guardado para esta análise."),
        Spacer(1, 4),
        _p("O índice resume as verificações desta recolha. O resultado depende da cobertura e do momento da observação.", "small"),
        _p("Resultados e recomendações", "heading"),
    ]
    if not ordered_findings:
        story.append(_p("Sem alertas nas regras executadas. A cobertura depende das verificações desta análise."))
    story.extend(_finding(finding) for finding in ordered_findings)

    if checks:
        story.extend([CondPageBreak(90), Paragraph("Evidências técnicas", TABLE_HEADING)])
        story.append(_evidence_table(checks))
    else:
        story.extend([
            _p("Evidências técnicas", "heading"),
            _p("Esta análise não tem medições detalhadas guardadas."),
        ])

    http = details.get("http") or {}
    for title, lines in (("HTTP / HTTPS", http_report_lines(http)), ("Cookies observados", cookie_report_lines(http))):
        for i, line in enumerate(lines):
            heading = [_p(title, "heading")] if i == 0 else []
            story.append(KeepTogether(heading + [_p(line, "small")]))
    headers = header_report_lines(details)
    for index_header, line in enumerate(headers):
        heading = [_p("Cabeçalhos de segurança", "heading")] if index_header == 0 else []
        story.append(KeepTogether(heading + [_p(part, "small") for part in line.split("\n")]))
        story.append(Spacer(1, 2))

    tls_lines = tls_report_lines(details)
    if tls_lines:
        story.append(_p("Certificado e cadeia TLS", "heading"))
        for line in tls_lines:
            story.extend([_p(line, "small"), Spacer(1, 2)])

    explanation_heading = _p("Explicações por verificação", "heading")
    if explanations is None or not explanations.items:
        story.extend([explanation_heading, _p("Sem explicações de IA guardadas para esta análise.")])
    else:
        intro = [
            explanation_heading,
            _p(f"Modelo {explanations.model}  /  {date_label(explanations.created_at)}", "label"),
            _p("Interpretação das medições recolhidas. Avalia as sugestões no contexto do website.", "small"),
            Spacer(1, 5),
        ]
        for item in explanations.items:
            paragraphs = [
                _p(f"{item.label} · {item.observation}", "item"),
                _p(item.explanation),
            ]
            if item.next_step:
                paragraphs.append(_p(item.next_step, "small"))
            paragraphs.append(Spacer(1, 7))
            story.append(KeepTogether(intro + paragraphs))
            intro = []

    with BytesIO() as buffer:
        doc = SimpleDocTemplate(
            buffer, pagesize=A4, title=f"Relatório WebSecAI {scan.domain}", author="WebSecAI",
            leftMargin=MARGIN, rightMargin=MARGIN, topMargin=92, bottomMargin=63,
        )
        doc.build(story, onFirstPage=_page, onLaterPages=_page)
        return buffer.getvalue()
