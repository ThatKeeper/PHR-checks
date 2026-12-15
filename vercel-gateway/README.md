# Pasarela de Vercel de PHR Consultas

Este directorio es **todo** lo que se despliega en Vercel. No contiene la aplicación ni guarda datos: solo reenvía cada
petición a la PC de la oficina por un túnel cifrado (Tailscale Funnel). Ver la guía completa en `../docs/pasarela-vercel.md`.

En Vercel: *Settings → Build and Deployment → Root Directory* = `vercel-gateway`.
Variables: `PHR_ORIGIN` (dirección del túnel) y `PHR_GATEWAY_SECRET` (igual que `GATEWAY_SECRET` en el `.env` de la PC).
