---
name: auditoria-seguridad
description: "Auditoría de seguridad de un proyecto o de un cambio, con severidad, archivo, línea y forma de explotarlo. Aplica al revisar seguridad, antes de publicar o al tocar autenticación, pagos, archivos subidos o datos personales."
---

# Auditoría de seguridad

Revisa y reporta con severidad (crítica, alta, media, baja), archivo, línea y cómo explotarlo:

1. **Secretos:** claves, tokens o contraseñas en el código o en el historial (`git log -p -S`), `.env` versionado.
2. **Inyección:** SQL armado con strings, comandos de shell con entrada del usuario, `eval`, plantillas sin escapar (XSS).
3. **Autenticación y autorización:** rutas sin verificar sesión, IDs que permiten ver datos de otros (IDOR), JWT sin verificar firma o expiración.
4. **Archivos:** subidas sin validar tipo y tamaño, rutas con `../`, descargas que exponen el disco.
5. **Dependencias:** corre el auditor del ecosistema si existe (`npm audit`, `pip-audit`, `cargo audit`) y lista lo crítico.
6. **Configuración:** CORS abierto, cookies sin `HttpOnly`/`Secure`, modo debug en producción, errores que filtran detalles internos.

Propón el arreglo mínimo para cada hallazgo. No ejecutes pruebas de explotación contra sistemas reales.
