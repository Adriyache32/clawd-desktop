---
name: revision-de-codigo
description: "Revisión de código con criterio de senior: alcance, correctitud, riesgos y pruebas. Aplica antes de un commit o un PR, al revisar un diff o una rama, o antes de dar una tarea por terminada."
---

# Revisión de código

1. Mira el alcance: `git diff --stat` y `git diff` (o la rama contra `main`). Lee el código tocado completo, no solo las líneas cambiadas.
2. Revisa en este orden y anota cada hallazgo con archivo y línea:
   - **Correctitud:** ¿hace lo que pide la tarea? Casos borde: vacío, nulo, negativos, unicode, concurrencia, zonas horarias.
   - **Seguridad:** entrada sin validar, SQL o comandos armados con strings, secretos en el código, permisos, rutas controladas por el usuario.
   - **Errores:** excepciones tragadas, mensajes que no ayudan, recursos sin cerrar.
   - **Tests:** ¿hay un test que falle sin el cambio? ¿cubre los casos borde?
   - **Diseño:** duplicación, nombres confusos, funciones de más de 50 líneas, acoplamiento nuevo.
3. Corre los tests y el linter del proyecto si existen.
4. Responde con tres listas: **Bloqueante**, **Debería arreglarse**, **Sugerencia**. Termina con un veredicto: aprobar, aprobar con cambios o rechazar.

No reescribas el código durante la revisión salvo que lo pidan. Sé concreto: "falta validar `qty <= 0` en `cart.ts:42`" en vez de "mejorar validaciones".
