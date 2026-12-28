---
name: tests-primero
description: "Desarrollo guiado por tests con el framework que ya usa el proyecto. Aplica al implementar una función nueva, corregir un bug o cuando pidan agregar pruebas."
---

# Tests primero

1. Descubre cómo se testea el proyecto (`package.json`, `pyproject.toml`, `Makefile`, carpeta `tests/`). Usa el framework que ya existe; no agregues otro.
2. Escribe primero un test que **falle** y que describa el comportamiento esperado. Córrelo y confirma que falla por la razón correcta.
3. Implementa lo mínimo para que pase. Corre el test de nuevo.
4. Agrega casos borde: entradas vacías, límites, errores esperados.
5. Refactoriza con los tests en verde. Corre la suite completa al final.
6. Si es un bug: el test debe reproducir el bug exacto antes del arreglo.

Nunca borres ni debilites un test existente para que pase. Si un test viejo está mal, explícalo y pide confirmación.
