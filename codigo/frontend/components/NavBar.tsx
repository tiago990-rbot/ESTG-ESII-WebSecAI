"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { clearToken, getToken, onAuthChanged } from "@/lib/api";
import type { MouseEvent } from "react";
import { useEffect, useState } from "react";
import { useAuthConfiguration } from "./AuthConfiguration";
import EyeMark from "./EyeMark";

export default function NavBar() {
  const router = useRouter();
  const pathname = usePathname();
  const [logged, setLogged] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const { registrationOpen } = useAuthConfiguration();

  useEffect(() => {
    const sync = () => setLogged(Boolean(getToken()));
    sync();
    return onAuthChanged(sync);
  }, [pathname]);
  useEffect(() => { setMenuOpen(false); }, [pathname]);

  function logout() {
    clearToken();
    setLogged(false);
    router.push("/login");
  }

  function handleBrandClick(event: MouseEvent<HTMLAnchorElement>) {
    event.preventDefault();
    router.push(logged ? "/investigations" : "/");
  }

  return (
    <nav
      className="navbar"
      aria-label="Navegação principal"
      onKeyDown={(event) => {
        if (menuOpen && event.key === "Escape") {
          setMenuOpen(false);
          document.getElementById("nav-toggle")?.focus();
        }
      }}
    >
      <Link className="brand" href={logged ? "/investigations" : "/"} onClick={handleBrandClick} aria-label="WebSecAI">
        <EyeMark />
        <span>WebSec<span className="brandAI">AI</span><small>THREAT INTELLIGENCE</small></span>
      </Link>
      <button id="nav-toggle" type="button" className="btn navToggle" aria-controls="main-nav-links" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? "Fechar menu" : "Abrir menu"}</button>
      <div id="main-nav-links" className={"navlinks" + (menuOpen ? " is-open" : "")}>
        {logged ? (
          <>
            <Link href="/investigations" aria-current={pathname.startsWith("/investigations") ? "page" : undefined}>Aplicações</Link>
            <Link href="/dashboard" aria-current={pathname === "/dashboard" ? "page" : undefined}>Análise técnica</Link>
            <Link href="/history" aria-current={pathname.startsWith("/history") ? "page" : undefined}>Histórico técnico</Link>
            <Link href="/usage" aria-current={pathname === "/usage" ? "page" : undefined}>Limites</Link>
            <Link href="/security-lab" aria-current={pathname.startsWith("/security-lab") ? "page" : undefined}>Security Lab</Link>
            <Link href="/profile" aria-current={pathname === "/profile" ? "page" : undefined}>Perfil</Link>
            <Link href="/about" aria-current={pathname === "/about" ? "page" : undefined}>Sobre</Link>
            <button className="linkButton" onClick={logout}>Sair</button>
          </>
        ) : (
          <>
            <Link href="/about" aria-current={pathname === "/about" ? "page" : undefined}>Sobre</Link>
            <Link href="/login" aria-current={pathname === "/login" ? "page" : undefined}>Entrar</Link>
            {registrationOpen === true ? <Link className="navCta" href="/register">Criar conta</Link> : null}
          </>
        )}
      </div>
    </nav>
  );
}
