"""Export clearly fictional report examples, without database or provider access."""
import argparse
from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluations.report_fixture import snapshot
from app.services.investigation_pdf import investigation_pdf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--exported-at", default=None, help="Optional ISO date for reproducible previews.")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    data = snapshot()
    data["finished_at"] = data["created_at"]
    (args.output / "WebSecAI_Demonstracao_Visual.pdf").write_bytes(investigation_pdf(data, args.exported_at))
    blocked = deepcopy(data)
    blocked["reports"] = []
    blocked["runs"][-1].update(status="rate_limited", message="CENÁRIO FICTÍCIO: janela de aceitação esgotada; sem renovação automática.")
    (args.output / "WebSecAI_Demonstracao_IA_Indisponivel.pdf").write_bytes(investigation_pdf(blocked, args.exported_at))
    print("Dois PDFs fictícios exportados; sem consultas ao alvo, a fontes ou a IA.")


if __name__ == "__main__":
    main()
