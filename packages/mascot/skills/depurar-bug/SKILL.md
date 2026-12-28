---
name: depurar-bug
description: "Depuración sistemática: reproducir, aislar, arreglar y verificar, sin intentos al azar. Aplica cuando algo falla, un test no pasa, hay un stack trace o el comportamiento no es el esperado."
---

# Depurar un bug

1. **Reproduce** el error con el comando o test más chico posible. Si no lo reproduces, no lo arregles todavía.
2. **Lee el error completo**: mensaje, archivo, línea y stack trace. Abre el código de cada nivel relevante.
3. **Formula una hipótesis** concreta y la prueba que la confirmaría o descartaría. Escríbela.
4. **Verifica** con evidencia (un print, un log, un test) antes de cambiar código.
5. **Arregla la causa**, no el síntoma. Agrega un test que falle sin el arreglo.
6. Si después de **dos intentos** el error sigue igual, para: resume lo que probaste, lo que descartaste y pide más contexto en vez de seguir intentando variantes.
