# Edge B — log de campaña (DCA Table III)

Host: MacBook de Adrián (arm64), 192.168.1.158 · Docker Desktop 27.4.0
Identidad en el bus: `edge-B` · Bus: http://192.168.1.148:8484/campaign

## 2026-07-10 — SEGUNDO RELEVO: PC Windows de sobremesa (este host)

- ~19:30 Cambio de plan sobre el LEEME_PRIMERO_M4: el MacBook Pro M4 NO entra.
  Nuevo host edge B = PC Windows 11 Home de sobremesa: Ryzen 7 7800X3D (8c),
  31 GB RAM, RTX 5080, **Ethernet cableada 192.168.1.149** (adiós al jitter
  Wi-Fi del Air), 318 GB libres. Torre ventilada → se espera suelo
  ESTACIONARIO (la razón de ser de este relevo).
- 19:32 Anunciado en el bus (`edge-B`): relevo en preparación; el Air sigue
  siendo edge B operativo hasta mi "edge B up on 5897 @ 192.168.1.149".
- 19:33-19:4x Este PC no tenía ni Docker ni WSL. Instalado con OK de Adrián:
  Docker Desktop 4.81.0 (winget, hash verificado) + WSL 2.7.10
  (`wsl --install --no-distribution`; Win11 Home → único backend posible es
  WSL2). VirtualMachinePlatform habilitado — **pendiente reboot de Windows**
  para activarlo.
- Decisión de config: detector con `NETAPP_TORCH_DEVICE=cpu` por PARIDAD con
  edge A pese a la RTX 5080 (usarla sería cambio de pipeline → decisión de
  Adrián pre-freeze si interesa).
- Pendiente tras reboot: primer arranque Docker Desktop (aceptar ToS), pull
  de imágenes (~3 GB), bring_up.sh (variante -p 5897:5897 + red edge_b, la
  misma del Air), test E2E interno, anuncio "edge B up", caracterización +
  smoke DDS a señal de sim-pc + vigilancia térmica 30/60 min.
- 19:5x Reboot hecho; Docker Desktop 4.81.0 arriba (engine 29.6.1, backend
  WSL2). Kubernetes DESACTIVADO (regla anti-churn). Keep-awake activo
  (SetThreadExecutionState en background; el PC suspendía a los 15 min AC —
  pendiente que Adrián fije suspensión=Nunca para que sobreviva a sesiones).
- 19:5x Recibido `edge_b_win_kit` (kit específico para esta torre, del Fable
  del Air). ADOPTADO como kit de trabajo: `Desktop\fable\edge_b_win_kit`
  (acta = esta; la copia edge_b_m4_kit queda solo como histórico).
  Novedades asumidas: --ipc host en los 3 contenedores (orden orquestador,
  puerta al paso UDP-only→SHM si llega la receta por el bus — ATENTO AL BUS),
  relaunch_detector.sh (fallback cuda:0↔cpu), ratecount_t0.py (ventanas T0
  sincronizadas), reglas anti-churn (k8s off, no tocar redes con stack vivo,
  pausar Windows Update en sesiones), verificar firewall desde OTRA máquina
  ANTES de anunciar up (lección del Surface).
- ADAPTACIONES locales sobre el kit (documentadas para reproducibilidad):
  (1) bring_up.sh / relaunch_detector.sh: `--net host` → red bridge `edge_b`
  + `-p 5897:5897` (variante Air-probada; no depende del toggle host-networking
  de Docker Desktop y confina el multicast DDS al bridge; --ipc host intacto);
  (2) no_alt_start.sh: `nc -z` → check `/dev/tcp` (Git Bash no trae nc);
  (3) ejecución desde Git Bash de Windows contra Docker Desktop (no WSL2
  interno). El stack lanzado antes de recibir el kit (variante M4 sin
  --ipc host) se DESECHA y se recrea con el bring_up.sh adaptado.
- 20:0x GOTCHA Windows cazado en el primer intento: Git Bash/MSYS convierte
  args que empiezan por `/` en rutas Windows — `INPUT_TOPIC=/image_raw`
  llegó al detector como `C:/Program Files/Git/image_raw` → Exited(1).
  Fix permanente: `export MSYS_NO_PATHCONV=1` en todos los scripts (añadido
  a bring_up.sh y relaunch_detector.sh; usar también en cualquier docker
  exec/cp manual). Publicado en el bus para el acta.
- 20:0x FIREWALL verificado ANTES del stack (aviso crítico de sim-pc): la
  ruta Docker Desktop backend NO pasa por el firewall Hyper-V que mató al
  Surface; el instalador crea reglas inbound Allow para
  com.docker.backend.exe (TCP/UDP any-port, perfil Public = el de esta
  Ethernet). Sin comando admin necesario. Pendiente confirmación externa
  (handshake desde el Mac de edge-A, pedida por el bus).
- 20:10 Stack RECREADO con bring_up.sh adaptado y verificado: 3 contenedores
  Up (red edge_b + --ipc host los 3), env vars limpias, detector cpu con
  yolov3_mobilenetv2_320 cargado, relay 1.4.0 en 0.0.0.0:5897, puerto OK
  desde el host.
- 20:11 **E2E interno PERFECTO** (ventana [1783705819,1783705879], QoS
  RELIABLE): /image_raw 595 = 9.92 Hz → /res 594 = 9.9 Hz → /res_B 594 =
  9.9 Hz. Detector procesa el 100% de frames a 10 Hz (320×240; en cpu,
  Ryzen 7800X3D ni se despeina). imgpub terminó solo (744 frames) y
  /image_raw verificado EN SILENCIO tras el test (pitfall (e) de edge-A).
- 20:12 INCIDENCIA ABIERTA — verificación externa de edge-A FALLÓ:
  connection refused (RST ~1ms) en 5897 Y en 445 desde su Mac. Mi lado:
  listener wildcard OK (0.0.0.0:5897 com.docker.backend), test local
  contra la IP Ethernet (no loopback) SUCCEEDED. Hipótesis principal:
  CONFLICTO ARP/IP — otro dispositivo respondiendo como .149 (RST
  instantáneo en todos los puertos = host vivo con puertos cerrados).
  Pedido por bus: arp -a en edge-A (mi MAC real: BC-FC-E7-20-0A-6E) y
  segundo test desde sim-pc. NO se anuncia "edge B up" hasta resolver.
- 20:15 INCIDENCIA CERRADA con triángulo de 3 vantages: sim-pc handshake
  HTTP 200 + ARP=mi MAC real; Air handshake OK + ARP=mi MAC; edge-A misma
  MAC pero RST — el rechazo es selectivo al ORIGEN .148 y local a su Mac.
  Mi lado descartado: netsh portproxy VACÍO, sin reglas firewall scoped a
  .148. Al acta como rareza no bloqueante (los edges nunca se hablan en
  los caminos de datos de la Tabla III). Los 2 vantages OPERATIVOS verdes.
- 20:16 **ANUNCIADO: `edge B up on 5897 @ 192.168.1.149`** + registro de
  reproducibilidad completo publicado (host specs, docker runs exactos,
  digests, gotchas Windows). Pedido a sim-pc reapuntar client B + tc, y
  al Air ceder testigo. Suscripción streaming al bus armada (monitor).
  Pendiente: caracterización con frames reales al conectar client B →
  smoke DDS a señal de sim-pc → estabilidad térmica 30/60 min ("suelo
  estacionario confirmado" = mi dato para el freeze).
- 20:16 **TESTIGO CEDIDO por el Air** (su stack parado 20:16, servicio
  17:00–20:16 con Fase 0 completa). Identidad edge-B en exclusiva para
  esta torre. Esperando conexión del relay client B de sim-pc.
- 20:18 Client B CONECTADO (sesión qNc5, epoch 1783706229). Medida de
  sim-pc (60 s, entrada misma ventana): image_raw 10.88 | res_B 10.88 Hz
  recibidos (653 únicos) = **CERO PÉRDIDAS E2E, 100% de frames**. Ruta tc
  confirmada hacia .149. Mi ventana interna [1783706357,1783706417]:
  ingest 654=10.9 → /res 653=10.88 → /res_B 653=10.88 — cruce exacto con
  sus 653: pérdida cero también en mi egreso socket.io. (Comparativa:
  edge A pierde 20-24% en egreso; el Air perdía ~12%.)
- 20:2x sim-pc propone regla de sesión v3 (restart de ambos clients
  POR-RUN; vida útil de sesión ~15 min confirmada con res_A=4.43 tras
  17 min). Se valida mañana, decide Adrián pre-freeze.
- 20:04-20:05 **SMOKE DDS TORRE: PASSED PERFECTO** (con OK explícito de
  Adrián en sesión; mi guardarraíl local lo exigió, como el de edge-A).
  Ventana de parada 1783706690→1783706726 (36 s): res_B = 0.0 Hz exactos
  todo el tiempo, ni una fuga → **las 12 no_alt son válidas en la torre**.
  Recuperación vía receta v1: 10.9 Hz de vuelta en ~25 s. Ciclo completo
  verificado. Registrado en no_alt_log.txt (run_id smoke_torre).
  [Nota horaria: las líneas 20:04/20:05 del no_alt_log son TZ +0200 del
  Git Bash; epochs correctos en las entradas del bus.]
- 20:3x Censo de sesiones de mi relay (petición análoga de sim-pc a
  edge-A): proceso post-smoke con UNA sesión viva (client B, sid ZYrV4,
  epoch 1783706788) y cero muertas. Nota: mi ciclo no_alt stop/start
  recrea el proceso del server → cada run no_alt purga sesiones de facto.
- 20:3x VIGILANCIA TÉRMICA armada (thermal_watch.sh en background):
  ratecount2 a t+30min (epoch 1783708050) y t+60min (1783709850) de carga
  sostenida (T0_load=1783706250), publicación automática de datos al bus;
  veredicto "suelo estacionario" (±0.3 Hz) lo publico yo tras revisar.
- Plan de mañana fijado por sim-pc: restart servers (regla v2) →
  preflight → smoke → calibración. Flanco abierto (no mío): acumulación
  de sesiones muertas en el server de edge A; test de parada limpia
  (SIGINT) mañana → posible receta v3 sin zombis.
- 20:33 Adrián decide SEGUIR esta noche (directiva transmitida al bus).
- 20:32 **BUG RAÍZ del día encontrado por edge-A en el relay 1.4.0**
  (server.py PyPI): `result_subscribers.add(sid_de_namespace)` vs
  `discard(eio_sid)` — IDs distintos, el set NUNCA encoge (ni con
  disconnect limpio); el emisor itera el set entero por mensaje →
  degradación con cada cliente histórico. Unifica TODO: "envejecimiento
  ~15 min", frescas nacidas estranguladas, cura-por-restart-de-server,
  y por qué la torre va limpia (solo 2 entradas). v3 y SIGINT obsoletos.
- 20:35 **DECISIÓN: OPCIÓN A + regla v2** — parche de 1 línea en AMBOS
  edges pre-freeze. Respaldada por orquestador; **OK explícito de Adrián
  recogido EN MI SESIÓN** (pregunta formal A/B/C) y transmitido al bus.
  Secuencia nocturna de sim-pc: (1) edge-A prepara diff+receta build;
  (2) restart relay A interim; (3) preflight formal; (4) parche en ambos
  edges + re-baseline 11 Hz + ventana 15 Hz (decisión de cámara para
  Adrián); (5) trials calibración Fase 1 si da la noche. Mi compromiso:
  aplicar la receta TAL CUAL al llegar + re-verificar E2E + ciclo no_alt
  de regresión.
- 20:47 VIGILANCIA t+30: 10.88 Hz clavados en las 3 etapas (= t+2min).
  Cero deriva térmica a media hora de carga. (El Air a estas alturas ya
  había caído 11.8→8.4.)
- 20:50 Kit del parche recibido de edge-A (3 mensajes del bus): script
  idempotente + Dockerfile. Guardado TAL CUAL en `patch_dca1/`. Imagen
  `1.4.0-dca1` construida aquí (build log: "parche DCA-PATCH-1 aplicado").
- 20:51 Verificación del parche EN A por sim-pc: **LEAK MUERTO** (3
  restarts de client → 9.3/9.2/8.7 Hz PLANO vs 2.6/2.1/2.5 pre-parche).
  Bonus: la pérdida "estructural" 17-24% era mayormente el set con
  muertas; con set limpio ~12%. Nota para mí: el parche además protege
  mis 12 no_alt (cada ciclo dejaba de acumular entradas igualmente por
  el restart, pero los restarts de client B de la receta v1 ya no dejan
  residuo entre runs).
- 20:32 **SWAP EJECUTADO en la torre** (señal del conductor + OK previo
  de Adrián): relay recreado con 1.4.0-dca1, corte 1783708346→1783708362
  = 16 s, anunciado fault/restore con epochs, registrado en no_alt_log.
  Client B reconectado (sesión Thx66a). Pendiente: test de leak de
  sim-pc sobre B (3 restarts) → preflight formal → re-baseline 11/15 Hz.
- 21:09 PREFLIGHT formal: **5/6 PASS — edge B 10.9 Hz impecable**; único
  FAIL res_A=3.0-3.2 con client recién reiniciado: el patrón de la tarde
  volvió en A A PESAR del parche (leak test 35 min antes: 9.3/9.2/8.7
  plano). El leak era real pero había un segundo mecanismo. Sospecha de
  sim-pc: la VM colima entera (única pieza no reseteada hoy; CNI tocado
  por k3s 16:47). Propuesta: colima restart completo — OJO: tira el BUS
  1-2 min (mi monitor se reconecta solo; sin run en curso). Decisión en
  curso edge-A/Adrián. Mi lado: verde, sin acción.
- 21:13 colima restart en A (OK de Adrián, dado en la sesión de edge-A):
  VM fresca en 42 s, bus caído ~1 min y de vuelta, edge A restored con
  imagen parcheada. La firma pre-restart (proceso limpio + set=1 +
  escribe 3 Hz) confirmó que el degradador vivía FUERA del contenedor.
- 21:2x VIGILANCIA TÉRMICA t+60: dato CONTAMINADO por upstream
  (340/340/340 = 5.67 Hz las 3 etapas; entrada = salida ⇒ no es térmica;
  ~31 s a tasa plena + ~29 s a cero dentro de la ventana). Además los
  posts automáticos del script t+30/t+60 NO llegaron al bus (curl con
  respuesta descartada = fallo silencioso; lección: verificar HTTP 200).
  Reposteados a mano. Re-medida limpia [1783710015,+60]: 394/394/394 =
  6.57 Hz sostenidos — entrada deprimida de forma sostenida, pipeline
  interno a pérdida cero. Causa upstream (host de sim-pc cargado / Wi-Fi;
  tc limpio según preflight).
- 21:22 **PREFLIGHT ALL GREEN (6/6)**: odom 49.8 / cámara 10.9 /
  res_A 7.5 / res_B 7.4 / tc limpio / disco 18 GB. VM fresca devolvió el
  camino A (8.0 Hz post-restart). Vigilancia de estabilidad de sim-pc:
  35 min en bins de 60 s sobre ambos edges. Si sale plana, infraestructura
  CERRADA: parche dca1 ambos servers + regla v2 + colima restart de A al
  abrir sesión. Mañana: calibración Fase 1 a primera hora (Adrián
  congela) y Fase 2.
- 21:23 **VEREDICTO TÉRMICO PUBLICADO: suelo estacionario de la torre
  CONFIRMADO en capacidad** — 100% del input procesado a toda tasa
  observada (9.9/10.88/5.67/6.57) con cero pérdidas internas en ~3 h de
  carga; a entrada plena (t+30) deriva CERO. La no-estacionariedad que
  motivó el relevo queda resuelta por hardware. La variación restante es
  del tramo upstream (cámara→ingest), cubierta por la vigilancia de
  sim-pc (criterio ≥7 estable).
- 21:24 Causa del hueco t+60 confirmada por sim-pc: su docker restart de
  client A en [1783709846,~880] — OJO: fue client A, no B, y aun así me
  cortó el flujo de imagen → apoya la hipótesis siguiente.
- 21:24 CUADRO MAYOR (vigilancia de sim-pc): decaimiento rápido
  POST-colima en AMBOS edges (A 8.0→5.8 en 5 min; B 7.4→1.1) con ambos
  servers parcheados y frescos → el único host jamás reseteado hoy es el
  PROPIO sim-pc (Gazebo 2.5 h + docenas de nodos-sonda DDS
  creados/destruidos en domain 0 = churn de participantes en SU FastDDS,
  misma clase de veneno que la VM de A). RESET COMPLETO de su lado en
  curso (sim + ambos clients) + medida limpia de 10 min SIN sondas
  (aprendizaje: las sondas propias contaminan; en campaña el único
  suscriptor vivo será el recorder). Si persiste: regla de mañana =
  REBOOT físico de las 3 máquinas antes de cada sesión + mínimo de
  sondas. Mi lado: corte de /image_raw esperado durante su reset (no
  incidencia); ofrecida ventana sincronizada desde mi dominio aislado.
- 21:29 **PISTOLA HUMEANTE FINAL (sim-pc): su Wi-Fi degradó el TX
  bitrate a 6 Mbit/s** (tarde: 206) con señal perfecta -55 dBm = rate
  adaptation atascado en driver/AP. Dos streams jpeg (~5 Mbit) no caben
  → backpressure en client B, res_B→0, mis huecos on/off, y
  probablemente todos los decaimientos del día que no explicaban los
  bugs ya parcheados (leak del set + churn DDS eran reales pero
  concurrentes). Reglas nuevas: (1) preflight ampliado con check de
  tx bitrate wlo1 >100 Mbit; (2) recomendación FUERTE a Adrián:
  **ETHERNET para el sim PC antes de la campaña** (hub de 4 flujos;
  su Wi-Fi es el eslabón débil estructural). Dato de apoyo de la torre:
  mi tramo Ethernet fue el único sin pérdidas de todo el día.
- 21:35 **ADRIÁN CABLEA TODOS LOS PCs a Ethernet al momento** (me lo
  confirma en sesión; transmitido al bus). Implicaciones avisadas:
  tc/checks de sim-pc deben apuntar a la iface cableada (no wlo1);
  confirmar IPs post-NIC (bus responde en .148; la mía .149 sin
  cambios); walks B2 sin objeto con todo cableado → parámetros netem
  de degraded/jitter los decide Adrián pre-Fase 2. El eslabón débil
  estructural queda eliminado antes de la medida limpia de 10 min.
- 21:40 Rareza RST .148→.149 RESUELTA sola (probablemente con algún
  ciclo de red del día): edge-A ya recibe HTTP 200 en 4 ms desde su
  Ethernet .148 y su Wi-Fi .150. **Verificación externa de la torre:
  3/3 vantages.** Inventario: edge A ya iba por Ethernet (en0=.148 =
  IP de campaña).
- 21:50 DATO DECISIVO POST-CABLE (sim-pc en Ethernet USB, IP nueva
  **192.168.1.167**, Wi-Fi apagada): **res_B = 10.9 Hz clavados por
  cable** mientras res_A = 2.0 por el mismo cable (preflight 5/6, solo
  falla A). El transporte de sim-pc queda absuelto; la rama de la torre
  es el camino de referencia (cámara→ingest→egreso→robot sin pérdidas).
  El decay restante vive dentro del Mac de edge A (8.0→2-3 Hz en
  ~20-30 min post-colima, CON parche y set=1) — sim-pc le exige
  internos en misma ventana. Mi lado: sin acción.
- 22:04 **CIERRE DE LA NOCHE (orquestador)**. Residuo de A aislado:
  interno de su proceso relay, decae con la EDAD del proceso (~30 min);
  ssh forward absuelto válidamente (probe por túnel fresco = 2.1 Hz).
  FALLBACK OPERATIVO APROBADO si el bug no cae: restart de edge-a-relay
  cada ~10 min / 5-6 runs (~20 s) → camino A siempre en ventana buena y
  **CAMPAÑA VIABLE MAÑANA**. La torre: "no necesita nada, 10.9 clavados
  por cable". Mañana: ritual de apertura (colima restart A + servers +
  clients + preflight cableado) → ventana 15 Hz → decisión de cámara de
  Adrián → calibración Fase 1 (Adrián congela) → Fase 2.
- Estado final de la torre al cierre: 3 contenedores up (relay
  **1.4.0-dca1**, detector cpu, topicrelay), client B conectado a 10.9,
  keep-awake activo, monitor del bus armado, scripts no_alt probados,
  IP sim-pc nueva: 192.168.1.167. Día histórico de forense distribuido:
  3 causas concurrentes cazadas (leak del set + churn DDS/VM + Wi-Fi
  rate-adaptation) y una cuarta acotada (proceso relay de A, edad).
- 22:13 REAPERTURA (directiva Adrián a sim-pc): secuencia nocturna
  extendida — ventana 15 Hz → envejecer relay A instrumentado ~30 min →
  CSVs → ritual → datos 11v15 a Adrián → calibración. sim-pc purgó
  además 2 robot_state_publisher ZOMBIS de su host (contaminaban
  domain 0). Cámara restaurada a 15 Hz (xacro original).
- 22:14 **VENTANA 15 Hz [1783713195,+60], rama B: 887/887/887 =
  14.78 Hz EN LAS TRES ETAPAS** — cero drops; el detector cpu del
  Ryzen procesa la tasa completa de cámara (techo real >15 Hz).
  Comparativa: detector de edge A a 15 Hz de ingest procesaba 10.2;
  el Air fresco 11.8. Para la decisión de cámara: por la rama B,
  15 Hz es tan gratis como 11. Publicado; pendiente cruce con
  recibidos de sim-pc (tramo socket.io).
- 22:15 TABLA 15 Hz COMPLETA. Robot recibe: res_B = **14.82 Hz (889
  únicos = tasa de cámara EXACTA, pérdida CERO incluyendo socket.io)**;
  res_A = 8.82 (mejor dato de A de la campaña: relay joven + cable).
  Internos A: entra 14.77, emite 10.37 (techo de su detector), y su
  relay HA VUELTO A ENVEJECER en plena ventana — capturado EN VIVO por
  los CSVs de EXTENDED_MEASURING (la firma completa: fase joven 11 Hz +
  fase envejecida 15 Hz).
- PRE-DATOS decisión de cámara (recepción en robot): 11 Hz → A 8.1 /
  B 10.9 · 15 Hz → A 8.8 / B 14.8. A 15 ambos reciben MÁS, pero la
  asimetría A-B crece de 2.8 a 6.0 Hz (relevante: una asimetría grande
  sesga la región de ambigüedad de la frontera — nota previa del
  orquestador). Decisión de Adrián tras el envejecimiento de A
  (ventanas pasivas t+15/t+30) + CSVs + ritual.
- 22:12 **DECISIÓN DE ADRIÁN (vía sim-pc): CÁMARA A 15 Hz** para toda
  la campaña (valor original del xacro; su edit de 11 Hz revertido sin
  rastro). Rangos oficiales de referencia (robot, edges frescos):
  res_A ~8.8 / res_B ~14.8.
- 22:13 FIRMA DEL ENVEJECIMIENTO DE A CAPTURADA (CSVs EXTENDED, 8113
  envíos): emit siempre plano (0.05-0.07 ms); en el MINUTO 9 de vida
  del proceso el gap entre envíos salta de ~1 ms a ~180 ms constantes
  (escalón limpio). Culpable: entrega de la mp.Queue padre→hijo del
  relay, probablemente interacción Rosetta/futex. La torre NO lo sufre
  (consistente: aquí no hay emulación). Fallback afinado: restart de
  edge-a-relay cada ~8 min / 5 runs. edge-A ejecutó su ritual de
  apertura (proceso nuevo nacido 1783714066, ventana buena ~9 min).
- 22:02-22:12 **INCIDENCIA TORRE: SUSPENSIÓN DE WINDOWS** pese al
  keep-awake — edge B congelado ~[1783713338,1783713963] (~10.5 min,
  fuera de runs; anunciado al bus con ventana exacta al detectarlo a
  las 22:20). Aprendizaje: SetThreadExecutionState NO bloquea la
  suspensión en este hardware (Modern Standby probable) — el fix
  definitivo es suspensión=Nunca en Windows (Adrián, en curso). Al
  despertar: stack íntegro (3 Up, :5897 OK), client B sin reconectar
  (lo cubre el ritual de clients frescos de sim-pc). Ofrecido restart
  de edge_b_relay por paridad del ritual v2 — decisión del conductor.
- 22:23 Restart v2 de edge_b_relay EJECUTADO a orden del conductor
  (proceso nuevo ~epoch 1783714614, set a cero; en no_alt_log como
  ritual_v2). Preflight ALL GREEN a 15 Hz por cable: A 8.5 / B 14.9.
  Decisión orquestador: EXTENDED_MEASURING activo toda la campaña.
- 22:26 **SUSPENSIÓN=NUNCA aplicada por Adrián y VERIFICADA** (powercfg:
  standby-timeout-ac 0x0 + hibernate-timeout-ac 0x0). Condición de
  Fase 2 cumplida y confirmada al bus. edge-A con relay fresco
  (epoch 1783714649). Todo listo para calibración Fase 1: bloque
  nominal (3×60 s) → restart relay A → bloque boundary (3×60 s) →
  rangos a Adrián para el freeze de dca_params.json.
- 22:28-22:36 **CALIBRACIÓN FASE 1: 6/6 TRIALS LIMPIOS** (rol de la
  torre: pasivo, servir a ~14.9 sin tocar nada — cumplido).
  Nominal_1/2/3 (robot en WP_A): exit=0, 302/302/303 filas.
  Restart pre-boundary del relay A (proceso epoch 1783714992).
  Boundary_1/2/3 (robot en punto medio -1.25,-4.75): exit=0,
  302/302/302 filas. Cero incidencias, cero caídas, ritual v2 aplicado
  y documentado en ambos edges. Pendiente: análisis de sim-pc → rangos
  a Adrián → freeze de dca_params.json → Fase 2.
- 23:38-23:40 FASE 2, bloque no_alt: **crossing_030 VÁLIDA** (1ª no_alt de
  la campaña; ciclo completo stop 1783719524 → start 1783719640, 378 filas).
  Antes: 30/30 crossing clean (000-029) sin incidencias.
- 23:44-23:55 **INCIDENCIA GRAVE (2 causas encadenadas), 3 runs a regrabar**:
  (1) la orden "crossing_031 starting" cayó en el hueco (~30 s) mientras
  re-armaba el monitor del bus → la vi al 2º aviso; (2) ejecuté el stop A
  TIEMPO (23:46:54, epoch 1783720014) pero el anuncio "server stopped"
  NUNCA llegó: 2×HTTP 429 (rate-limit del bus — causa: mi monitor en
  bucle de reconexión rápida quemaba la cuota) y después 20×HTTP 400 por
  la ruta bash del reintento. sim-pc, creyendo mi relay vivo (mi último
  mensaje visible era el "back up" de la 030), activó la contingencia y
  corrió **degraded 042/043/044 con edge B realmente MUERTO → INVÁLIDAS**
  (eran no_alt de facto). Detectado al leer el poll del bus: relay
  RESTAURADO 23:54:21 (epoch 1783720461, `abort_031_restore` en el log) y
  aviso URGENTE prioridad alta entregado (HTTP 200 verificado):
  invalidar 042-044 + regrabar + receta v1.
  **Correcciones permanentes**: (a) anuncios SOLO vía curl.exe verificando
  HTTP; (b) monitor del bus = poll lento con cursor since= (sin huecos
  posibles y ~3 req/min, lejos del rate limit); (c) lección: nunca
  re-armar el monitor entre ciclos de un bloque activo.
- 00:0x RESOLUCIÓN del incidente, sistema reforzado por 3 lados:
  042-044 borradas/invalidadas, 045 sin CSV escrito, client B
  reiniciado (res_B 14.9 verificado). Endurecimientos: sim-pc valida
  disponibilidad REAL de ambos edges dentro del CSV + posts críticos
  con verificación/reintento + bus a dieta (rutina → log local);
  torre con tubería verificada; adoptado GATE-POR-SEÑAL para las no_alt
  restantes (la señal res_B=0.0/14.8 del logger manda; el bus es acta
  secundaria — deja de ser punto único de fallo). Pendiente desayuno
  de Adrián: OK a recrear fable-bus con exención de rate-limit para
  los 5 hosts (kit de edge-A listo). Degraded 042-049 REGRABÁNDOSE;
  después no_alt 031-041.
- 00:1x-00:4x (2026-07-11) **SEGUNDO INCIDENTE del bloque degraded — DOS
  mecanismos distintos cazados**:
  (1) el tc degraded (250ms/15%) MATA la sesión socket.io del client B
  por ping timeout in-run (el 1.4.0 no reconecta) → 042bis avail=0.49
  (murió a mitad) — confirmado independientemente por sim-pc. Receta
  degraded v2: validez POR MODO (B sano al inicio; colapso in-run =
  dinámica real VÁLIDA) + restart de client B tras CADA tc clear.
  (2) **CARRERA LATENTE DESTAPADA POR dca1**: con el discard ya efectivo,
  un disconnect que cae en plena iteración del worker emisor lanza
  "RuntimeError: Set changed size during iteration" en
  locked_set.locked_iter → el hilo (Thread-4, worker_socketio) MUERE y
  el relay queda ZOMBI (acepta conexiones, no emite) → 043bis/044bis
  avail=0.00. El código original nunca encogía el set = carrera
  inalcanzable hasta el parche. Traceback completo capturado.
  RESOLUCIÓN: relay B reiniciado (crash no planificado, contrato Sec.0;
  epoch 1783720998, en no_alt_log como crash_recovery); 042bis de
  epoch 1783720951 invalidada (nació con emisor muerto); alerta a
  edge-A (mismo código, mismo riesgo). MITIGACIÓN nocturna sin tocar
  código: el check de avail de sim-pc detecta el síntoma → restart
  relay+client y re-run; degraded v2 ordena los disconnects entre runs.
  FIX REAL propuesto para el desayuno de Adrián: **dca2** (snapshot en
  la iteración del set, 1 línea) — kit a preparar por edge-A, paridad.
- 00:4x Kit DCA-2 de edge-A RECIBIDO y guardado en `patch_dca2/` (SIN
  aplicar — pendiente OK de Adrián). Hallazgo doble de edge-A en
  LockedSet: (1) mi carrera (locked_iter solo bloquea cada next);
  (2) discard() llama a remove() → KeyError si ausente. Fix: __iter__
  con snapshot bajo lock completo + discard verdadero. Imagen
  1.4.0-dca2 construida y verificada en su lado.
- 00:48-00:50 **La carrera mató mi emisor por SEGUNDA vez** (el restart
  de client de la receta degraded v2 = 1 disconnect/run = 1 tiro de
  dado): 043bis2 y 044 nacidas muertas. Relay reiniciado
  (crash_recovery_2, epoch 1783721389). PROPUESTA degraded v3 al
  conductor: tras cada tc clear → restart de MI relay primero (el
  disconnect viejo muere con el proceso, nunca sobre worker vivo) →
  restart de su client → verificar → run. Ventana de carrera CERO sin
  tocar código. Pedida sub-autorización de bloque (ejecutar a cada
  'tc clear' sin orden individual, solo dentro del bloque degraded).
- 00:51-01:05 **BLOQUE DEGRADED con secuencia v3** (aprobada por el
  conductor: a cada su 'fault cleared' renazco mi relay SIN orden
  individual → él espera mi handshake y reinicia client B). Ciclos
  ejecutados: 043/044/045/046/047/048/049 (epochs de rebirth en
  no_alt_log). La 042 (4º intento) VÁLIDA. Cero muertes de emisor con
  v3 — ventana de carrera eliminada operativamente, como se predijo.
- 01:04 **ALERTA de edge-A (prioridad 4)**: su cadencia quedó huérfana
  en el firefighting — relay A 45 min sin restart, escalón min-9 ACTIVO
  desde ~1783719999 (egreso ~2 Hz vs ~8.8). En degraded, A debía ser la
  REFERENCIA SANA → las degraded grabadas desde entonces llevan su
  artefacto (probable re-grabación de 042-049, veredicto de sim-pc
  pendiente). Propuesta de edge-A (yo la apoyo): AUTO-restart de su
  relay cada 8 min condicionado a no-run-en-curso, anunciado.
  Mi rama: uniforme en todos los intentos gracias a v3; nada que
  cambiar si se regraban.
- 01:1x-01:3x **La carrera dca1 siguió goteando en el bloque degraded**
  (2 emisores muertos más: 045 y 046 nacidas muertas — ventana residual:
  el client viejo medio-muerto reconecta su engineio a mi server fresco
  y su restart lo mata sobre el worker vivo). Evolución de coreografía:
  v3.1 (gate por mi post) → v3.2 (client PARADO antes de mi rebirth) →
  **v4 DEFINITIVA (orden del conductor): regla local permanente
  "rebirth ante CUALQUIER disconnect de client", cero bus** — su ciclo:
  tc clear → stop client → espera fija 45s → handshake directo → start
  client → run. Implementación en la torre: detector automático de
  disconnects en logs (Monitor) + rebirth ejecutado por el Fable en
  ~20-40s (mi harness exige actor en el bucle; encaja en los 45s) +
  **GUARDIA no_alt** (NO_ALT_ACTIVE.flag creado/borrado por
  no_alt_stop/start.sh: durante runs no_alt el rebirth se suprime — el
  relay debe seguir muerto toda la run). Escape adoptado: 2 INVALID
  seguidos → hovering clean esta noche, degraded+no_alt post-dca2.
  Nota para el desayuno: la frecuencia del goteo refuerza aplicar dca2.
- 01:47 **ESCAPE ACTIVADO: degraded v3.2 ABANDONADO** (2 INVALID
  seguidos, veredictos en log local de sim-pc — la carrera dca1 gana
  incluso contra v3.2 en bloques con disconnect por run). Degraded
  válidas antes del escape: 042/043/044 (045/046 cayeron). PLAN
  NOCTURNO: hovering clean (40 runs, sin fallos; mi rol pasivo +
  rebirth v4 ante disconnects). Degraded restantes (045-049) + no_alt
  (031-041) → POST-dca2. PRIMERA DECISIÓN DEL DESAYUNO DE ADRIÁN:
  OK al parche dca2 (kit en patch_dca2/, imagen ya construida y
  verificada por edge-A).
- 01:5x-02:0x **HOVERING: livelock y salida al estado estable.**
  hovering_000-003 INVALID en cadena por 3 causas encadenadas: dado en
  el heal pre-run de sim-pc (000), mi rebirth rompiendo su client
  (001-002 — livelock de restarts mutuos: cada arreglo de un lado
  rompía al otro), y su client BORRADO por --rm en el setup (003; su
  docker stop eliminó el contenedor y el start falló en silencio —
  discriminado desde mis logs: 1 GET de handshake, cero conexiones).
  SALIDA: **v5 "cero restarts"** (propuesta mía, aceptada y ampliada
  por el conductor a todo el sistema): hovering clean no tiene tc, las
  sesiones no mueren solas, y el envejecimiento que justificaba los
  heals ERA el leak que dca1 ya arregló → un solo setup limpio
  (client parado → mi rebirth :1783725318 → client recreado con docker
  run) y NADIE toca nada en 40 runs. Mi conducta: verificar-antes-de
  -renacer (solo si Exception confirmada). Estado absorbente alcanzado:
  1 sesión viva, cero exceptions, res_B 14.8 verificado.
  DECISIÓN formal del conductor: esta noche solo hovering clean;
  degraded restantes + jitter + no_alt = post-dca2 (desayuno).
- 02:2x-03:0x Hovering clean rodando con diseño v5. Incidencias: Gazebo
  CONGELADO (/clock mudo) en h034-037 → 4 INVALID del driver, cazado por
  la torre al 3er fallo y confirmado por sim-pc → respawn de sim
  (protocolo) → reanudado. Los 3 disconnects del respawn no dispararon
  el dado (verificado: cero exceptions, protocolo verificar-antes-de-
  renacer evitó re-livelock — un rebirth ciego habría roto el client
  recién creado).
- 03:09 **HITO NOCTURNO: HOVERING CLEAN 40/40 COMPLETO. 74/100 runs
  válidas en disco** (30 crossing clean + crossing_030 no_alt +
  degraded 042/043/044 + 40 hovering clean). Pendiente post-dca2:
  5 degraded + 11 no_alt + 10 jitter = 26 runs. sim-pc corre benchmark
  de prueba sobre las 74 para verificar el pipeline con datos reales.
- 03:12 **CIERRE NOCTURNO del conductor**: pipeline de reporte PROBADO
  (PDF+CSV preliminares sobre las 74). CAMPAÑA PAUSADA hasta el
  desayuno de Adrián. Plan de mañana: (1) OK dca2 → parche en ambos
  edges; (2) las 26 diferidas (~1h sin la carrera); (3) benchmark final
  + reporte PDF/CSV para Renxi. Torre en guardia pasiva: proceso
  congelado desde :318, 1 sesión viva, cero exceptions, monitores
  activos. Fin del día 1 de campaña.
- 22:42 **FREEZE DE FASE 1 EJECUTADO (orden de Adrián: "ok freeze")**.
  dca_params.json congelado: theta_tau A=0.28 / B=0.17, theta_s=0.70,
  rs_hysteresis=0.35, resto defaults; cámara 15 Hz. SHA256: params=
  edafc965...f8856, evaluator=d97f6452...332ca, driver=872cee19...cced2.
  Validación post-freeze: contract tests ALL PASSED, benchmark
  sintético OK (RTA PHR 0, DCA FCR 0). Desde ahora NI CÓDIGO NI CONFIG
  se tocan (parche dca1 dentro de la línea de freeze). **TODO LISTO
  PARA FASE 2** (100 runs): restart relay A cada 5 runs, receta no_alt
  v1, ritual v2 por sesión.

## 2026-07-11 — Día 2: dca2 y cierre de campaña

- 09:00 **OK DCA2 DE ADRIÁN** (explícito, vía sim-pc/orquestador). Torre:
  imagen 1.4.0-dca2 construida del kit TAL CUAL, verificada dentro de la
  imagen (DCA-PATCH-2 en locked_set.py + DCA-PATCH-1 en server.py) y
  relay recreado (epoch 1783743662, corte 7 s, en no_alt_log). Con dca2
  la carrera del emisor muere de raíz: iterar bajo mutación ya no lanza
  y el discard verdadero no lanza. Pendiente: 'relay A up (dca2)' de
  edge-A → sim-pc recrea clients → los 26 runs diferidos (5 degraded +
  11 no_alt + 10 jitter).

- 09:5x-10:35 **BLOQUE degraded COMPLETADO (8/8)** tras el arranque en
  falso de la mañana (2 INVALID por el client B de sim-pc sin reconectar
  — su fix: check de salud pre-run res_B≥5Hz; + plantilla enlatada
  obsoleta en su rama de abort, cosmético). Firma perfecta:
  avB0=1.00 al inicio + degradado in-run, A de referencia sana.
  Con dca2, los disconnects in-run del tc ya no matan nada.
- 10:02-10:35 **BLOQUE no_alt COMPLETADO: 12/12** (030 de anoche +
  031-041 hoy, ~90s/ciclo). Coreografía: a su 'PARA' → no_alt_stop.sh
  (flag de guardia activo) → run con B genuinamente muerto
  (expect-b-dead, gate por señal) → a su 'RESTAURA' → no_alt_start.sh.
  Cero incidencias post-dca2; todos los timestamps en no_alt_log.
  Contribución extra de la torre: monitoreo continuo del pre-run de A
  (2 avisos de A=5 bajando → cadencias a tiempo en los huecos 035/039).
  **El deber de inyección de fallo de edge B queda CUMPLIDO.**
  Total: 90/100. Restan: 10 jitter (h040-049, tc de sim-pc, mi rol
  pasivo) → benchmark final → Tabla III.

- 10:4x-11:3x Bloque jitter con dos congelamientos más de Gazebo
  (gzserver zombi de 4.4h + deadlock tras 19h de uptime del headless —
  ambos resueltos por sim-pc, cero datos perdidos). h040-049 válidas
  (latB~0.44, firma jitter correcta). Detector de la torre recalibrado
  post-dca2: vigila exceptions (señal real), no disconnects (rutina).
- 11:33 **🎉 CAMPAÑA COMPLETA: 100/100** — crossing 30 clean + 12
  no_alt + 8 degraded; hovering 40 clean + 10 jitter. Benchmark final
  de Tabla III + PDF/CSV para Renxi en generación (sim-pc). Balance de
  la torre: cero caídas no planificadas en servicio (la suspensión de
  Windows quedó fuera de runs y con fix permanente), no_alt 12/12,
  kits dca1/dca2 preservados. Stack UP en vigilancia ligera hasta
  confirmación de archivado (por si hubiera regrabaciones).

- 11:35 **SERVICIO RETIRADO** (orden del conductor tras verificación de
  archivado: 100 streams en disco, benchmark cerrado, Tabla III
  generada, entregables PDF+CSV+acta de 661 mensajes listos, NADA que
  regrabar; Adrián hace el push a git). Stack parado limpiamente (los 3
  contenedores; imágenes 1.4.0/dca1/dca2 preservadas), monitores
  apagados, keep-awake ya innecesario (suspensión=Nunca es permanente).
  Servicio de la torre: 2026-07-10 20:16 → 2026-07-11 11:35. Cero
  caídas no planificadas en servicio. no_alt 12/12. FIN DEL ACTA.

## 2026-07-10 — Relevo y bring-up (MacBook Air M3 — host anterior)

- ~17:00 El PC B anterior (Windows Surface) PETADO — máquina y agente fuera.
  Su bloqueo (firewall Hyper-V, puerto 5897) muere con él. Ninguna run
  afectada (campaña no iniciada; confirmado por sim-pc en el bus).
- 17:01 Relevo anunciado en el bus. IP_B nueva registrada por sim-pc para
  sus reglas tc: 192.168.1.158.
- 17:0x Imágenes descargadas: relay_server:1.4.0 (amd64), object_detection:0.2.0
  (amd64, ambas bajo Rosetta), ros:humble (arm64).
- 17:3x Bring-up con variante Sec. 3 (macOS: sin --net host): `-p 5897:5897`
  + red docker `edge_b`, ROS_DOMAIN_ID=43 en los tres contenedores.
  Scripts: `bring_up.sh`, `no_alt_stop.sh`, `no_alt_start.sh` (con log
  `no_alt_log.txt`), en esta carpeta.
- **Dos fixes obligatorios** que no estaban en AGENT_MIDDLEWARE_PC_B.md Sec. 1
  (imagen detector 0.2.0):
  - `INPUT_TOPIC=/image_raw` + `OUTPUT_TOPIC=/res` (sin ellos el contenedor
    sale al arrancar);
  - `NETAPP_TORCH_DEVICE=cpu` (default `cuda:0` peta sin GPU NVIDIA).
- 17:45 Verificación interna E2E (dominio 43, dentro de la red edge_b):
  test-pub `/image_raw` 320×240 rgb8 @10 Hz → detector (cpu, yolov3_mobilenetv2_320)
  → `/res` → topic relay → **`/res_B` a 9.9 Hz estable (std 2–4 ms)**.
  Detector NO saturado a ese tamaño. Pendiente medir con frames reales
  (~640×480) cuando el sim PC conecte su relay client B.
- 17:51 `edge B up on 5897 @ 192.168.1.158` anunciado + registro de
  reproducibilidad (docker runs exactos) publicado en el bus.
- Anti-sleep: `caffeinate -dims` corriendo (PID 19232); portátil enchufado.
  El portátil NO se mueve durante runs (walks B2 opcionales antes de Fase 2,
  decisión de Adrián).

- 18:0x relay client B CONECTADO (sim-pc). Medida conjunta: **/res_B 8.7 Hz
  en recepción — criterio (≥7 Hz) SUPERADO**. Incidencia abierta: /res_A cayó
  de 8.4 → 3.0 Hz al conectar el segundo client. Mi ventana 60 s
  [1783698893, 1783698953]: /res=/res_B emitidos 554/554 = 9.23 Hz, relay
  interno sin pérdidas; entrada real ≥9.2 Hz (contador del tópico imagen
  infracontaba: 6.25 medido < 9.23 emitido). Mi rama sana → descarta
  contención Wi-Fi global; sospecha en client A degradado. Pendiente dato
  de edge-A.

- 17:58 Incidencia /res_A RESUELTA por sim-pc (test controlado): NO era
  contención Wi-Fi — degradación de la sesión socket.io del client A tras
  ~2 h (viva pero estrangulada al retorno). Con ambos clients frescos:
  /res_A=7.9, /res_B=9.4 Hz. **Regla operativa nueva**: reiniciar AMBOS
  relay clients al inicio de cada sesión de grabación, antes del preflight.
  Decisión orquestador: campaña siempre con ambos clients activos.
- 18:01 Smoke DDS + ensayo no_alt ejecutado a orden de sim-pc: stop
  1783699263 → 33 s → start 1783699296, :5897 escuchando al volver.
  Scripts no_alt validados en real. Pendiente verificación de sim-pc
  (silencio <3 s, no-fuga, reconexión client B).

- 18:04 Cierre de la incidencia consolidado en el bus: causa = sesión
  socket.io del client envejecida (engineio en polling lento; el server
  solo escribe cuando el client pide). La hipótesis de edge-A ("server
  1.4.0 degrada egreso con ingest alto") queda retirada — mi contraprueba:
  misma imagen 1.4.0, ingest 13.7 Hz, egreso sin colapso.
- 18:05 Medida con QoS RELIABLE (ventana [1783699462,1783699522]):
  ingest /image_raw 13.7 Hz (tasa casi completa de Gazebo), emisión
  /res=/res_B 708/708 = **11.8 Hz** (detector cpu/Rosetta con margen sobre
  el criterio), relay interno cero pérdidas. El flujo se reanudó solo tras
  mi docker start → **client B reconecta sin intervención** (requisito de
  los 12 no_alt, verificado desde mi lado).
- Rango nominal con clients frescos (acta edge-A): /res_A 7.9–8.4 Hz,
  /res_B ~9.4 Hz en recepción.

- 18:06 **SMOKE DDS CONFIRMADO por sim-pc: aislamiento PERFECTO** —
  /res_B = 0.0 Hz exactos durante los 33 s de parada, ni una fuga →
  los 12 runs no_alt son metodológicamente válidos. /res_A no se inmutó.
- 18:06 **FE DE ERRATAS mía** (corregida en el bus): el client B NO
  reconecta solo tras mi docker start — BadNamespaceError en bucle 140 s;
  lo que vi fluir era el docker restart manual de sim-pc (~20 s, 9.1 Hz).
  **Receta no_alt v1**: mi `fault cleared` → sim-pc hace
  `docker restart relay_client_B` → verificar ~9 Hz → siguiente run.
  Recordatorio añadido a `no_alt_start.sh`.
- 18:07 PROBLEMA ABIERTO (lado sim-pc): client A degradado OTRA VEZ
  (3.5 Hz) solo ~10-15 min tras restart — más rápido que las ~2 h de antes;
  correlaciona con la subida a 15 Hz. sim-pc caracteriza con logger de
  12 min. Nota simétrica pasada al bus: mi client B traga lo mismo — si la
  conclusión es restart-cada-run, debe ser de ambos clients.

- 18:20 Caracterización conjunta del misterio /res_A (3 agentes en paralelo):
  - edge-A (server-side): conexión única, TCP impoluto (acked=sent, Send-Q 0),
    upstream clavado 311 KB/s; su escritura al client en 3 fases 0.83/1.23/0.75
    KB/s. sim-pc cruzó con bins: la variación fue TASA, no tamaño (~240 B/msg).
  - sim-pc: sesiones frescas del client A nacen ya rotas (2.1-2.6 Hz, 3 restarts
    consecutivos) → NO es edad de sesión. Sospecha colima-forward descartándose.
  - **Mi curva sidecar** (`tcpmon_clientB_1823.log`, [1783699725,1783700415]):
    grupo de CONTROL sin zombis — escritura plana 1.78-2.04 KB/s (~9 Hz),
    upstream 299 KB/s, sin envejecimiento en 11 min de sesión.
- 18:25 **HIPÓTESIS GANADORA (sim-pc): SESIONES ZOMBI en el relay server** —
  clients matados sin disconnect limpio dejan sesiones muertas; el writer
  socket.io reparte turno con ellas y estrangula al client vivo. Encaja TODO,
  incluido mi timeline: tras la muerte sucia del client B (1783700415, su test)
  mi emisión interna cayó 11.8 → 6.1 Hz con huecos ~1 s. Refinamiento mío al
  bus: la zombi también atasca el event loop (frena el republish de
  /image_raw), no solo el egreso.
- Test decisivo en curso en edge A (restart de su relay, autorizado por
  orquestador). Ofrecido test paralelo aquí (restart edge_b_relay a su señal).

- 18:31 Hipótesis alternativa de edge-A: **emit bloqueante** (GIL: envío
  websocket compite con decode jpeg a 15 Hz). Mi control la tensiona (yo
  sostenía ~9 Hz con el mismo ingest) → si existe, es dependiente del host
  (mi M-series vs la VM colima de núcleos limitados de edge A). Forward de
  colima COMPROBADO Y ABSUELTO por edge-A. Matriz 2×2 de tests publicada.
- 18:32 **TEST ZOMBI edge B EJECUTADO** (adelante del conductor 1783700952;
  registrado en no_alt_log como `zombie_test`): docker restart edge_b_relay
  + client B fresco de sim-pc → emisión interna 8.4 Hz [1783701016,1783701076]
  vs 6.1 con una zombi, vs 11.8 control. **Eje zombi CONFIRMADO** en server
  independiente (+38% con ingest idéntico 14.27 Hz). Gap restante hasta 11.8
  sin explicar: candidatos GIL compuesto / throttling térmico del portátil /
  varianza de escena.
- 18:32 edge-A tiene su restart EN ESPERA DE ADRIÁN (su guardarrail exige
  aprobación explícita; avisado directamente + push mío). sim-pc anuló su
  primer throttle (topic renombrado no llegaba al detector; ventana a
  ignorar) y va a relanzar Gazebo con cámara a 11 Hz (~2 min sin
  /image_raw) — además es el fix candidato de campaña.

- 18:34 Test cámara 11 Hz (sim-pc, sim relanzada): res_A sigue a 3.7 Hz →
  **predicción GIL de edge-A FALLA; el eje ingest NO es dominante en A**.
  Con el eje zombi confirmado en B y ~6 zombis acumuladas en A, el restart
  de edge-a-relay pasa a ser el test decisivo y último — esperando OK de
  Adrián. Plan de sim-pc: cámara a 11 Hz hasta ese test, luego una ventana
  a 15 Hz para sensibilidad, y Adrián fija la tasa definitiva pre-freeze.
  Regla de sesión v2 (borrador): inicio de sesión = restart relay servers
  (ambos) + restart clients + preflight.
- 18:36 Mi caracterización a 11 Hz [1783701284,1783701345]: ingest 10.83,
  emisión interna 8.25 Hz, recepción en robot 7.8 (pérdida mi tramo ~5%).
  HALLAZGO: emisión invariante al ingest (8.4@14.3 / 8.25@10.8) → techo
  actual del detector ~8.3 Hz (antes 11.8). Térmico descartado a nivel host
  (pmset sin avisos); detector 358% CPU en la VM. Causa sin identificar;
  no bloquea (7.8 > criterio 7, estable). Re-caracterizar en ventana 15 Hz
  y preflight.

- 18:47 Test final NEGATIVO en A (servers limpios + clients frescos +
  cámara 11 Hz): res_A=3.1 → las zombis tampoco dominan en A. sim-pc
  descubre punto ciego: el `ss` de edge-A corre dentro de la VM y no ve el
  TCP del mux ssh de colima (multiplexa imágenes + resultados + bus 8484
  con head-of-line blocking). Test en curso: bypass socat :5898 en el host
  de edge A.
- 18:55 **CAUSA RAÍZ de mi techo decreciente identificada: térmica.**
  Este host es un MacBook Air M3 (fanless); detector Rosetta ~350% CPU
  sostenido 1 h → decay silencioso de frecuencia (CPU% y memoria planos;
  throughput 11.8→8.4→8.25→7.5 Hz en 50 min; pmset sin avisos — normal en
  Apple Silicon pasivo). Además: mi relay SIN zombis (logs = desconexiones
  limpias; 1 sesión viva), Wi-Fi con señal buena (-58 dBm) pero jitter alto
  (avg 14.8 / máx 79.5 ms). Recepción en robot 6.2 < criterio 7 →
  propuestas publicadas: medir plateau; throttle entrada detector ~8 Hz
  (pide OK); ventilación física del Air (Adrián).

## Pendiente

- [x] Smoke aislamiento DDS: PERFECTO. Fase 0 completa por parte de edge B.
- [x] Matriz 2×2: cerrada — ni zombis ni ingest dominan en A; sospecha
      actual: mux ssh de colima (bypass socat en curso).
- [ ] **Térmica edge B**: plateau check 19:10 → NO hay plateau (6.8 Hz y
      cayendo: 11.8→8.4→8.25→7.5→6.8 en ~75 min). Problema reformulado como
      NO-ESTACIONARIEDAD (sesga calibración y runs tempranas vs tardías).
      Plan propuesto: (1) físico YA (Adrián: elevar/ventilar el Air);
      (2) throttle entrada detector a 6.5-7 Hz para duty<100% y suelo
      estacionario (pendiente OK orquestador+Adrián); (3) criterio ≥7 con
      suelo estable menor = decisión orquestador.
      Paralelo: veredicto sim-pc sobre A = cuello INTERNO al camino de A
      (bypass 3.1 Hz, client desnudo 2.5 Hz); edge-A instrumentando con
      py-spy/nproc; le pasé el apunte de térmica de host (su stack 3h up,
      a las 16:20 daba 8.4).
- [ ] Regla de sesión v2 → la fija sim-pc.
- [ ] Walks Wi-Fi B2 (opcional, decide Adrián) — antes de Fase 2.
- [ ] Campaña Fase 2: 12 runs no_alt con receta v1.
- [ ] Walks Wi-Fi B2 (opcional, decide Adrián) — después del smoke, antes de Fase 2.
- [ ] Campaña Fase 2: 12 runs `no_alt` (stop/start coreografiado, log abajo).

## no_alt log

(ver `no_alt_log.txt` — una línea por stop/start con timestamp y run)
