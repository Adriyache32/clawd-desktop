"""Modo consejo: varias IA opinan por separado y una síntesis las une.

Sirve para decisiones donde una sola respuesta no basta: elegir una
arquitectura, revisar un plan antes de que Claude toque el código o pedir una
segunda opinión sobre un diff. Por defecto usa modelos gratuitos (no gasta tu
límite de Claude); puedes sumar a Claude como miembro o presidente.

Flujo
1. Cada miembro responde en paralelo, sin ver a los demás.
2. El modelo de síntesis recibe las respuestas anonimizadas (Opinión A, B, C...) y
   escribe: respuesta final, en qué coinciden, en qué difieren y confianza.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from . import providers as P

MEMBER_PROMPT = ("Eres miembro de un consejo de expertos en software. Responde en español, directo y con "
                 "argumentos concretos. Si algo es incierto, dilo. Máximo 220 palabras.")
CHAIR_PROMPT = ("Sintetizas las opiniones de un panel de expertos. Recibes opiniones independientes y anónimas. "
                "Escribe en español, con este formato exacto:\n"
                "RESPUESTA: la mejor respuesta, combinando lo correcto de cada opinión.\n"
                "COINCIDEN: puntos en que coinciden (viñetas cortas).\n"
                "DIFIEREN: desacuerdos y quién tiene razón y por qué (viñetas cortas, o 'nada relevante').\n"
                "CONFIANZA: alta, media o baja, con una frase.\n"
                "No inventes datos que ninguna opinión respaldó.")
PLAN_TASK = ("Un agente de código (Claude Code) va a hacer esta tarea sin supervisión:\n«{task}»\n\n"
             "Archivos del repositorio (parcial):\n{files}\n\n"
             "Propón el mejor plan en pasos numerados, los riesgos que debe evitar y cómo verificar que quedó bien.")
REVIEW_TASK = ("Un agente de código terminó esta tarea:\n«{task}»\n\nEste es su resumen:\n{result}\n\n"
               "Y este el diff (puede estar recortado):\n{diff}\n\n"
               "Revisa como un senior: ¿cumple la tarea?, bugs, riesgos de seguridad, tests que faltan. "
               "Termina con VEREDICTO: aprobar, aprobar con cambios o rechazar.")


def pick_members(n: int = 3, include_claude: bool = False, recs: list[dict] | None = None) -> list[dict]:
    """Elige miembros diversos: un modelo por proveedor, los mejores primero."""
    recs = P.recommend(include_claude=include_claude, limit=20) if recs is None else recs
    seen, members = set(), []
    for r in recs:
        if r["provider"] in seen:
            continue
        seen.add(r["provider"])
        members.append(r)
        if len(members) >= n:
            break
    if len(members) == 1:    # con un solo proveedor, usamos dos modelos distintos de él
        for r in recs:
            if r not in members and r["model"] != members[0]["model"] and r["provider"] != "pollinations":
                members.append(r)
            if len(members) >= min(n, 2):
                break
    return members


NEEDS_MORE = ("La revisión por varios modelos necesita al menos dos modelos que respondan en paralelo. Agrega una clave gratis "
              "(Google AI Studio o Groq, sin tarjeta) en Modelos, o instala Ollama.")


def ask(question: str, members: list[dict] | None = None, chair: dict | None = None,
        on_progress: Callable[[str, dict], None] | None = None, max_tokens: int = 500) -> dict:
    """Corre el consejo. Devuelve {'question','members':[...],'synthesis','chair','seconds'}."""
    t0 = time.time()
    members = members if members is not None else pick_members()
    progress = on_progress or (lambda _k, _d: None)
    if len(members) < 2:
        return {"question": question, "members": [], "synthesis": "", "chair": None, "seconds": 0,
                "error": NEEDS_MORE}
    results: list[dict] = [{"brain": m, "answer": "", "error": "", "seconds": 0.0} for m in members]

    def run(i: int) -> int:
        m = members[i]
        s = time.time()
        try:
            results[i]["answer"] = P.chat(m["provider"], m["model"],
                                          [{"role": "system", "content": MEMBER_PROMPT},
                                           {"role": "user", "content": question}], max_tokens=max_tokens)
        except P.ProviderError as exc:
            results[i]["error"] = str(exc)
        results[i]["seconds"] = round(time.time() - s, 1)
        return i

    progress("start", {"members": members})
    with ThreadPoolExecutor(max_workers=len(members)) as pool:
        for fut in as_completed([pool.submit(run, i) for i in range(len(members))]):
            i = fut.result()
            progress("member", {"index": i, **results[i]})

    ok = [r for r in results if r["answer"]]
    if not ok:
        return {"question": question, "members": results, "synthesis": "", "chair": None,
                "seconds": round(time.time() - t0, 1), "error": "Ningún miembro respondió: " +
                "; ".join(f"{P.PROVIDERS[r['brain']['provider']].name}: {r['error']}" for r in results)}
    if len(ok) == 1:
        return {"question": question, "members": results, "synthesis": ok[0]["answer"], "chair": ok[0]["brain"],
                "seconds": round(time.time() - t0, 1), "note": "Solo respondió un miembro: no hubo deliberación."}

    opinions = "\n\n".join(f"Opinión {chr(65 + i)}:\n{r['answer']}" for i, r in enumerate(ok))
    chain = ([chair] if chair else []) + [r["brain"] for r in ok]
    progress("chair", {"chair": chain[0]})
    try:
        synthesis, used = P.chat_auto([{"role": "system", "content": CHAIR_PROMPT},
                                       {"role": "user", "content": f"Pregunta:\n{question}\n\n{opinions}"}],
                                      chain, max_tokens=max_tokens + 200)
    except P.ProviderError as exc:
        synthesis, used = "", None
        return {"question": question, "members": results, "synthesis": "", "chair": None,
                "seconds": round(time.time() - t0, 1), "error": f"La síntesis no respondió: {exc}"}
    out = {"question": question, "members": results, "synthesis": synthesis, "chair": used,
           "seconds": round(time.time() - t0, 1)}
    progress("done", out)
    return out


def sections(synthesis: str) -> dict:
    """Separa RESPUESTA / COINCIDEN / DIFIEREN / CONFIANZA (tolerante a formatos raros)."""
    keys = ("RESPUESTA", "COINCIDEN", "DIFIEREN", "CONFIANZA")
    out, current = {k: "" for k in keys}, "RESPUESTA"
    for line in synthesis.splitlines():
        head = line.strip().lstrip("#*- ").upper()
        hit = next((k for k in keys if head.startswith(k)), None)
        if hit:
            current = hit
            line = line.split(":", 1)[1] if ":" in line else ""
        out[current] += line.strip("* ") + "\n"
    return {k: v.strip() for k, v in out.items()}


def plan(task: str, files: str, members: list[dict] | None = None, **kw) -> dict:
    return ask(PLAN_TASK.format(task=task, files=files[:3000] or "(no es un repo git)"), members, **kw)


def review(task: str, result: str, diff: str, members: list[dict] | None = None, **kw) -> dict:
    return ask(REVIEW_TASK.format(task=task, result=result[:2000], diff=diff[:12000] or "(sin cambios)"), members, **kw)
