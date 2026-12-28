# Paquete `.deb`

`build-deb.sh` arma un `.deb` de arquitectura `all` sin depender de
`dpkg-deb`, usando solo `python3`, `tar`, `gzip`, `ar` y `sha256sum`.

```bash
packaging/build-deb.sh
# packaging/dist/clawd_6.3.0_all.deb
# packaging/dist/clawd_6.3.0_all.deb.sha256
```

Instalar (Debian/Ubuntu):

```bash
sudo apt install ./packaging/dist/clawd_6.3.0_all.deb
clawd doctor
```

Revertir:

```bash
sudo apt remove clawd
```

## Reproducibilidad

El script fija `mtime`, dueño, grupo y orden de `tar` con `SOURCE_DATE_EPOCH`
(por defecto, la fecha del último commit) y usa `gzip -n` y `ar D`. Dos
construcciones del mismo commit deben dar el mismo SHA-256:

```bash
packaging/build-deb.sh >/dev/null
h1=$(sha256sum packaging/dist/clawd_6.3.0_all.deb)
packaging/build-deb.sh >/dev/null
h2=$(sha256sum packaging/dist/clawd_6.3.0_all.deb)
test "$h1" = "$h2" && echo "reproducible: $h1"
```

El paquete instala:

- `/usr/bin/clawd`
- `/usr/lib/clawd/` (mascota, módulos `clawd/` y las 7 skills)
- `/usr/share/applications/clawd.desktop`
- `/usr/share/pixmaps/clawd.png`
- `/usr/share/doc/clawd/` (README, LICENSE, NOTICE, CHANGELOG)
