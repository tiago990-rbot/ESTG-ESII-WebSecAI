"use client";

import Link from "next/link";
import { useAuthConfiguration } from "@/components/AuthConfiguration";
import InvestigationLens from "@/components/InvestigationLens";

export default function HomePage() {
  const { registrationOpen } = useAuthConfiguration();
  return (
    <main className="container wb-home">
      <section className="wb-homeHero">
        <div>
          <h1>A segurança da tua aplicação</h1>
          <p>Vê o que está exposto, liga os resultados ao código e organiza o que merece atenção primeiro.</p>
          <div className="actions">
            <Link href="/investigations" className="btn primary">Analisar aplicação →</Link>
            {registrationOpen === true && <Link href="/register" className="btn wb-ghost">Criar conta</Link>}
          </div>
          {registrationOpen === false && <p className="muted smallNote">Acesso reservado ao grupo.</p>}
        </div>
        <InvestigationLens />
      </section>
      <section className="grid card" aria-label="Áreas de análise">
        <div className="wb-methodSteps">
          <article><h2>Análise técnica</h2><p>Verifica a configuração pública do domínio e compara recolhas.</p></article>
          <article><h2>Threat Intelligence</h2><p>Consulta fontes de exposição e abuso ligados ao domínio.</p></article>
          <article><h2>Security Lab</h2><p>Revê código autorizado e associa a revisão à aplicação.</p></article>
        </div>
      </section>
    </main>
  );
}
