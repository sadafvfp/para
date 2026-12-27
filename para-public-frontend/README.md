# Para Payesh — Main Public Frontend (`para-public-frontend`)

The Main Public Website for **Para Payesh** (Pardazesh Afzar Rayaneh Amin), built against the public API stack of `para-backend` (`DJANGO_SETTINGS_MODULE=para_backend.settings.api`, `docker-compose.public.yml`).

## Scope
- Regular public and authorized user workflows only (zero company-panel / `is_company` features).
- 5 monitoring categories supported by the public backend:
  - Air Quality (`/payesh`)
  - Environmental Sound / Noise (`/sound`)
  - Weather Stations (`/weather`)
  - Industrial Stacks (`/stacks`)
  - Water Quality (`/water`)
- Single-station detail views (`/station/:category/:slug`), authorized station directory (`/my-stations`), historical paginated tables + Excel export (`/history/:category/:slug`, including `KIT` & `MULTI_GAS` sub-devices), interactive Line & Bar charts (`/charts/:category/:slug`), and Urban-TV kiosk display (`/Urban-TV/:slug`).
- Bilingual Persian (`fa`, RTL, Jalali calendar) and English (`en`, LTR, Gregorian calendar) with Light & Dark themes.

## Development
```bash
npm install
npm run dev
```

By default, Vite proxies `/auth`, `/kwz`, and `/health` to `http://127.0.0.1:8007` (matching `para-backend/docker-compose.public.yml`). Override `VITE_DEV_API_PROXY` (e.g., `http://127.0.0.1:8002` for `docker-compose.dev.yml`) or set `VITE_API_BASE` in `.env.local`.

## Production Build & Quality Checks
```bash
npm run lint
npm run build
```
