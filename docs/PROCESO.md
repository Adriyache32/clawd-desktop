# Cómo se trabaja en este repo

Proceso corto, pensado para que una sola persona pueda mantenerlo y para que
cualquiera pueda entrar sin preguntar.

## Ciclo

1. **Issue primero.** Un bug o una idea se abre como issue con su plantilla. Si
   no cabe en una frase, es un sprint, no una tarea.
2. **Etiqueta.** Toda issue lleva al menos un `area:` y, si aplica, un `agent:`
   y un `platform:`. Sin etiqueta no entra en la hoja de ruta.
3. **Rama.** `fix/<tema>`, `feat/<tema>`, `docs/<tema>` o `copy/<tema>`. Corta y
   con un solo propósito.
4. **Prueba antes del código.** Un test que falla, el código que lo hace pasar, y
   después el resto.
5. **PR.** Un PR, un tema. Descripción con qué cambia, qué límite tiene y qué se
   probó en una máquina real.
6. **CI.** `py_compile`, `pyflakes`, `unittest` y `bash -n`. Verde para mergear.
7. **Release.** Cada 5 a 7 días, con tag y notas.

## Reglas de copy

- Una idea por frase.
- El dato antes que el adjetivo.
- Nada de "se configura sola", "la mejor" ni "sin que se note". Si no se puede
  demostrar en una captura, no se escribe.
- Los comandos y los nombres de archivo, en su idioma real.

## Reglas de código

- Solo biblioteca estándar en `clawd/`. Sin dependencias nuevas sin justificarlo
  en el PR.
- Cada función externa que falle tiene que degradar, no romper: la mascota nunca
  puede tumbar a un agente.
- Todo cambio en la configuración de otro programa deja respaldo y una orden de
  reversión.

## Licencias

- Código propio, MIT. Nunca se copia código AGPL de otros proyectos de mascotas.
- Antes de añadir una dependencia o un modelo, se comprueba su licencia y se
  anota en `docs/licencias.md`.
- El personaje es de Anthropic: ver [NOTICE](../NOTICE).
