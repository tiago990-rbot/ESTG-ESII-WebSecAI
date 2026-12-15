from io import BytesIO
from datetime import timezone
from html import escape
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Paragraph, Spacer
from app.services.report_tls import tls_report_lines
from app.services.scan_service import saved_explanations, stored_scan_details


def safe_paragraph(text, style):
    return Paragraph(escape(str(text)), style)


def generate_scan_pdf(scan, findings) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=f"Relatório WebSecAI {scan.domain}", author="WebSecAI")
    styles = getSampleStyleSheet()
    story = []

    story.append(safe_paragraph("WebSecAI — Relatório de análise técnica", styles["Title"]))
    story.append(Spacer(1, 12))
    story.append(safe_paragraph(f"URL: {scan.url}", styles["Normal"]))
    story.append(safe_paragraph(f"Domínio: {scan.domain}", styles["Normal"]))
    collected = scan.created_at.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    story.append(safe_paragraph(f"Recolha: {collected}", styles["Normal"]))
    story.append(safe_paragraph(f"Score: {scan.score}/100", styles["Normal"]))
    story.append(safe_paragraph(f"Nível de risco: {scan.risk_level}", styles["Normal"]))
    story.append(Spacer(1, 12))
    story.append(safe_paragraph("Resumo", styles["Heading2"]))
    story.append(safe_paragraph(scan.summary or "Sem resumo.", styles["Normal"]))
    story.append(Spacer(1, 12))
    details = stored_scan_details(scan)
    tls_lines = tls_report_lines(details)
    if tls_lines:
        story.append(safe_paragraph("HTTPS e certificados", styles["Heading2"]))
        for line in tls_lines:
            story.append(safe_paragraph(line, styles["Normal"]))
        redirect = details.get("http", {}).get("http_to_https_redirect")
        status = "sim" if redirect is True else "não observado" if redirect is False else "por confirmar"
        story.append(safe_paragraph(f"Redirecionamento HTTP para HTTPS: {status}", styles["Normal"]))
        story.append(Spacer(1, 12))
    story.append(safe_paragraph("Resultados e recomendações", styles["Heading2"]))
    if not findings:
        story.append(safe_paragraph("Sem alertas nas regras executadas. A cobertura depende das verificações desta análise.", styles["Normal"]))

    for finding in findings:
        story.append(safe_paragraph(f"{finding.title} — {finding.severity}", styles["Heading3"]))
        story.append(safe_paragraph(f"Categoria: {finding.category}", styles["Normal"]))
        story.append(safe_paragraph(finding.description, styles["Normal"]))
        story.append(safe_paragraph(f"Recomendação: {finding.recommendation}", styles["Normal"]))
        story.append(Spacer(1, 8))

    story.append(safe_paragraph("Explicações por verificação", styles["Heading2"]))
    explanations = saved_explanations(details)
    if explanations is None:
        story.append(safe_paragraph("Sem explicações de IA guardadas para esta análise. Os resultados técnicos disponíveis estão neste relatório.", styles["Normal"]))
    else:
        stamp = explanations.created_at.strftime("%d/%m/%Y %H:%M UTC")
        story.append(safe_paragraph(f"IA: {explanations.model} · {stamp}", styles["Normal"]))
        story.append(safe_paragraph("Interpretação das medições recolhidas. Cada recomendação deve ser avaliada no contexto do website.", styles["Normal"]))
        for item in explanations.items:
            paragraphs = [
                safe_paragraph(f"{item.label} · {item.observation}", styles["Heading3"]),
                safe_paragraph(item.explanation, styles["Normal"]),
            ]
            if item.next_step:
                paragraphs.append(safe_paragraph(item.next_step, styles["Normal"]))
            story.append(KeepTogether(paragraphs))

    doc.build(story)
    pdf = buffer.getvalue()
    buffer.close()
    return pdf
