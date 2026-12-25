"""Answer questions from saved facts. The model selects a topic, not factual prose."""
from app.services.intelligence import QUESTIONS


def topic_answers(snapshot):
    rows = snapshot["evidence"]
    by_provider = lambda names: [e for e in rows if e["provider"] in names]
    public = by_provider({"osint", "hibp_catalog", "exposure"})
    technical = by_provider({"technical"})
    current = by_provider({"urlhaus", "threatfox"})
    priorities = snapshot["brief"]["priorities"]
    joined = next((action for action in priorities if any(ref.endswith("-kev") for ref in action["evidence_ids"])), None)

    def answer(key, text, references, caveat, assessment="hypothesis"):
        ids = list(dict.fromkeys(references))[:8]
        return {
            "key": key, "answer": text[:650], "evidence_ids": ids, "confidence": "low" if not ids else "medium",
            "caveat": caveat, "assessment": assessment if ids else "insufficient",
        }

    def ids(entries):
        return [entry["id"] for entry in entries]

    return {
        "history": answer("history",
            f"Há {len(public)} registo(s) público(s) ou sinal(is) de exposição associados à pesquisa." if public else "A recolha não guardou referências relevantes a incidentes anteriores.",
            ids(public), "Conferir a fonte e distinguir a data do incidente da publicação ou consulta."),
        "identity": answer("identity",
            "Os resultados passaram a filtragem por domínio. Confirma a organização e o ativo na fonte original." if public else "Faltam referências públicas relevantes para confirmar a identidade do ativo referido.",
            ids(public), "Uma menção ao domínio por terceiros pode ter um contexto diferente."),
        "current_signals": answer("current_signals",
            f"Os catálogos de malware devolveram {len(current)} registo(s). Abre as referências para conferir as datas e os estados nas fontes." if current else "A recolha não guardou sinais dos catálogos de malware para este domínio.",
            ids(current), "Um registo de reputação pode ser histórico. A avaliação de compromisso atual exige evidência adicional."),
        "technical": answer("technical",
            technical[0]["description"] if technical else "O dossiê não tem achados técnicos com evidência associada para resumir.",
            ids(technical), "A conclusão aplica-se à medição guardada e ao âmbito da análise.", "supported"),
        "correlation": answer("correlation",
            joined["reason"] if joined else "Não há uma relação documentada entre um incidente anterior e a configuração atual nesta recolha.",
            joined["evidence_ids"] if joined else [],
            "A correspondência por CVE liga o aviso à dependência reportada. A revisão implantada e o compromisso do alvo continuam por verificar."),
        "priorities": answer("priorities",
            priorities[0]["title"] + ". " + priorities[0]["reason"] if priorities else "Faltam sinais ou medições com detalhe suficiente para propor uma ação prioritária.",
            priorities[0]["evidence_ids"] if priorities else [],
            "Valida a ação na revisão e no ambiente correspondentes.", "supported"),
    }


def decision_report(snapshot, answers, topic):
    priorities = snapshot["brief"]["priorities"]
    picked = answers[topic]
    summary = picked["answer"]
    if topic == "correlation" and picked["evidence_ids"]:
        summary = "O CISA KEV regista exploração de uma falha associada à revisão do Lab. Confirma se essa revisão está em produção."
    if priorities and topic != "priorities":
        summary += " Primeiro passo: " + priorities[0]["title"] + "."
    limits = snapshot["coverage_summary"]["notes"][:7]
    observations = [{"text": picked["answer"], "evidence_ids": picked["evidence_ids"]}] if picked["evidence_ids"] and topic != "correlation" else []
    combined = answers["correlation"]
    correlations = [{
        "text": combined["answer"], "evidence_ids": combined["evidence_ids"], "kind": "contextual_link",
        "confidence": "medium", "caveat": combined["caveat"],
    }] if len(combined["evidence_ids"]) >= 2 else []
    return {
        "summary": summary[:1400], "observations": observations,
        "recommendations": [{"text": p["title"], "evidence_ids": p["evidence_ids"]} for p in priorities],
        "limitations": limits,
        "intelligence": {
            "conclusions": [{**obs, "kind": "observation", "confidence": picked["confidence"], "caveat": picked["caveat"]} for obs in observations],
            "correlations": correlations, "questions": [answers[key] for key in QUESTIONS],
            "actions": [{"priority": p["priority"], "action": p["title"][:500], "reason": p["reason"][:350],
                         "validation": p["validation"], "evidence_ids": p["evidence_ids"]} for p in priorities],
            "gaps": limits,
        },
    }
