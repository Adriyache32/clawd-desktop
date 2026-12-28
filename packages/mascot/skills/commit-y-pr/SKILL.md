---
name: commit-y-pr
description: "Mensajes de commit y descripciones de pull request claros, con el porqué antes del qué. Aplica al hacer commit, abrir un PR o resumir cambios para el equipo."
---

# Commits y pull requests

**Commit**
- Un commit por cambio lógico. Revisa `git diff --staged` antes.
- Título en imperativo, máximo 72 caracteres: `Corrige redondeo del total en el carrito`.
- Si el repo usa Conventional Commits (mira `git log --oneline -20`), respétalo: `fix(cart): ...`.
- Cuerpo: por qué se hizo el cambio y qué efecto tiene, no una lista de archivos.

**Pull request**
- Título igual de claro que un buen commit.
- Secciones: **Qué cambia**, **Por qué**, **Cómo probarlo** (pasos concretos), **Riesgos**.
- Menciona issues relacionados y cualquier migración, variable de entorno o paso manual.

Nunca hagas `push --force` a ramas compartidas ni commitees archivos de secretos (`.env`, claves).
