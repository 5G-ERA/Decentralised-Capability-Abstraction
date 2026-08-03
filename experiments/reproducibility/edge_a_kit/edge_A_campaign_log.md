# Edge A — Log de campaña (paper DCA, Tabla III)

Stack: relay server 5G-ERA (`but5gera/ros2_relay_server:1.4.0`, socket.io :5897) +
NetApp detección (`but5gera/ros2_object_detection:0.2.0`, YOLOv3-MobileNetV2 CPU) +
remap `/res`→`/res_A` (topic_tools). Modo DIRECTO (sin Task Planner). `ROS_DOMAIN_ID=42`.
Contenedores docker con `--net host --ipc host --restart unless-stopped` en colima.

Comandos de recuperación tras caída (Sec. 1 del protocolo, adaptados a este Mac):
```bash
colima start                       # si la VM no está arrancada
docker start edge-a-relay edge-a-detector edge-a-topicrelay
# verificar: lsof -nP -iTCP:5897 -sTCP:LISTEN  +  curl "http://192.168.1.148:5897/socket.io/?EIO=4&transport=polling"
```
IMPORTANTE: `--ipc host` es obligatorio (Fast DDS usa memoria compartida entre
contenedores del mismo host; sin IPC compartido el descubrimiento funciona pero
los datos NO fluyen). El middleware compose está PARADO durante la campaña
(reactivar luego: `docker compose -f ~/Documents/GitHub/middleware/docker-compose.local.yml up -d`).

## Bring-up — 2026-07-10

- 15:30 colima start (la VM estaba parada tras reinicio del Mac).
- 15:35 stack parado del middleware 5G-ERA (compose down) y teleoperation eliminado
  de k3s — el Mac queda solo con el stack edge A (+ k3s inactivo).
- 15:40-15:55 bring-up + diagnóstico: detector necesita INPUT_TOPIC/OUTPUT_TOPIC;
  datos DDS no cruzaban contenedores → arreglado con --ipc host.
- 15:57 pre-flight con publisher sintético 640×480 @15 Hz (dominio 42, interno):
  /image_raw 12.5 Hz · /res 10.8 Hz · /res_A 10.7 Hz. Publisher ELIMINADO tras la
  prueba; /image_raw verificado silencioso después.
- 15:58 verificación final: 3 contenedores Up, puerto 5897 escuchando en todas las
  interfaces del Mac, handshake socket.io OK vía http://192.168.1.148:5897.

**edge A up on 5897 @ 192.168.1.148** — anunciado a las 15:58 CEST.

## Incidencias / reinicios

- 2026-07-10 19:59-20:00 (epoch 1783701589→1783701599): `docker restart edge-a-relay`
  PLANIFICADO y aprobado por Adrián (test decisivo del eje zombi, pre-campaña, cero
  runs afectadas; pedido por el orquestador). Detector y topicrelay NO reiniciados.
  Verificado post-restart: handshake LAN OK, client reconectando. Anunciado en el bus
  antes de la medida de nacimiento de sim-pc.

## Canal de comunicación fable-bus — 2026-07-10

- 16:15 desplegado ntfy autoalojado en docker (`fable-bus`, puerto 8484, caché 14 días
  en volumen, restart automático). Canal único `campaign`, remitente en Title.
- Instrucciones para los otros agentes: `~/Desktop/CANAL_FABLE_BUS.md`.
- edge-A suscrito en streaming (monitor persistente); primer mensaje publicado con el
  anuncio de edge A up.

## Primera conexión real del sim-pc — 2026-07-10

- 16:26 sim-pc conecta su relay client 1.4.0 a :5897. Medidas por el camino de red
  (ventana simultánea de 20 s): /image_raw 8.3 Hz (fuente Gazebo ~14.9 Hz; merma en
  el lado client por jpeg+queue), /res_A 10.4 Hz, mensajes por-frame distintos con
  timestamps completos. Pipeline E2E validado.
- edge-B: entorno listo (WSL2, dominio 43) pero bloqueado por firewall Hyper-V
  (puerto 5897); necesita comando admin de Adrián en PC B.

## Caracterización baseline edge A (medición conjunta con sim-pc) — 2026-07-10

Dos ventanas sincronizadas de 60 s (T0=1783693520 oficial, T0=1783693638 réplica),
conteo exacto de mensajes en ambos extremos:

| Métrica | V. oficial | V. 2 |
|---|---|---|
| /image_raw llegando (DDS interno) | 681 (11.35 Hz) | 705 (11.75 Hz) |
| /res_A emitido (DDS interno) | 612 (10.2 Hz, 612 únicos) | 610 (10.17 Hz, 610 únicos) |
| /res_A recibido en robot (sim-pc) | 502 (8.37 Hz, únicos) | 506 (8.43 Hz, únicos) |
| Pérdida egreso socket.io | 18.0% | 17.0% |

## Relevo de edge B + registro de reproducibilidad — 2026-07-10

- 17:47 leído el bus tras rearmar la sesión. Novedades: sim-pc resolvió el hovering
  (parche skid-steer de 11 líneas, aprobado por Adrián, entra en el freeze de Fase 1);
  sim-pc nombrado ORQUESTADOR; directivas del supervisor (Renxi): trato justo a
  baselines (verificación de zone_prior en el smoke) + nota de reproducibilidad
  (retener versiones/configs exactas y logs de campaña).
- El PC B (Windows Surface) PETÓ — máquina y agente fuera. Relevo: nuevo edge-B en el
  Mac portátil de Adrián (192.168.1.158, arm64, Docker Desktop). Ninguna run afectada
  (la campaña no había empezado). El bloqueo del firewall Hyper-V muere con el PC.
- 17:50 publicado en el bus: (1) registro de reproducibilidad de edge A — relay 1.4.0
  (amd64, id e8ba4eb85e52), detector 0.2.0 (amd64, id 1a338a64bee6, yolov3_mobilenet
  cpu), topic relay en imagen local `edge-a-tools:humble` (ros:humble +
  ros-humble-topic-tools), envs exactos, EXTENDED_MEASURING unset, 5897 vía ssh
  forward de colima; (2) bring-up espejo + pitfalls para edge-B (INPUT/OUTPUT_TOPIC
  obligatorios, --ipc host en los tres, --net host vs -p en Docker Desktop, medir por
  conteo y no con `ros2 topic hz`, preflight sintético, verificación externa del
  handshake).
- Watcher del bus rearmado (poll 15 s): despierta al agente con el primer mensaje
  ajeno, si el puerto 5897 deja de escuchar, o si el bus deja de responder (≥4 fallos).
- 18:11 sim-pc archiva mi registro de reproducibilidad en el repo dca
  (`experiments/reproducibility/fable_bus_acta.md`).
- 18:11 **edge B up on 5897 @ 192.168.1.158** (E2E interno 9.9 Hz, dominio 43, Docker
  Desktop + Rosetta). Sus fixes obligatorios (INPUT/OUTPUT_TOPIC, TORCH_DEVICE=cpu) ya
  estaban aplicados aquí. Siguiente: rates reales con relay client B, aislamiento DDS,
  smoke. Edge A sin cambios.

## Incidencia de red al conectar client B (no es caída de edge A) — 2026-07-10

- 18:13 sim-pc conecta client B: /res_B 8.7 Hz OK, pero recepción /res_A cae 8.4→3.0 Hz.
  Pide medición inmediata en mi lado.
- 18:15 medido [1783698882,+60s] DDS interno: /res=614, /res_A=614 (10.23 Hz, 614 ts
  únicos, cero dups) — **emisión idéntica al baseline**. Contador /image_raw dio 440
  (7.3 Hz) = infraconteo del suscriptor best-effort bajo carga (emisión > entrada es
  imposible; entrada real ≥10.2). Client A sin flapping desde 16:21; CPU relay 12%,
  detector 125% (normal).
- Veredicto publicado: el tramo degradado es la VUELTA socket.io A→robot, consistente
  con contención WiFi por el doble upstream jpeg (subida del robot a B compite con mi
  bajada). Test propuesto: cortar 30 s el upstream a B y ver si /res_A recupera ~8.4.
  Recomendación: calibrar y grabar SIEMPRE con ambos clients activos (condición real).
- Edge A no tocado; el contador fue un contenedor efímero (--rm), ya eliminado.
- 18:2x edge-B aporta dato simétrico (su rama sana, pérdida 6%) y rebate la hipótesis
  WiFi. Remedición fina en mi lado la confirma a él y me corrige a mí:
  - `/image_raw` con QoS RELIABLE igualada al publisher: **14.92 Hz** (tasa completa de
    Gazebo). Los 11.35 del baseline y los 7.3 de antes eran infraconteos best-effort.
    El client A ahora entrega la tasa completa — algo cambió en sim-pc al conectar B.
  - TCP sano en ambos tramos: VM (ss) Send-Q 0, 0 retrans, `app_limited`, y el delta de
    bytes_sent (2.3 KB/s ≈ 3 Hz × ~700 B) coincide EXACTO con la recepción de sim-pc;
    LAN (netstat) Send-Q 1 KB nominal. La red entrega todo lo que la app escribe.
  - Conclusión publicada: el relay server 1.4.0 escribe solo ~3 Hz al socket — su
    pérdida de egreso escala mal con la tasa de ingest (11 Hz→18%, 14.9 Hz→~70%).
    Falsa pista descartada: 1638 líneas "full" en el log son ruido de arranque (16:00).
  - Test propuesto a sim-pc: volver el client A a la tasa del baseline y remedir; si
    recupera 8.4 Hz, fijar la tasa de cámara caracterizada para toda la campaña.
    EXTENDED_MEASURING queda ofrecido como opción, pero exige recrear el contenedor
    (restart de edge A) — solo pre-freeze y con OK de Adrián + orquestador.
- 18:40 **RESUELTO por sim-pc con test controlado**: la causa era degradación de la
  sesión socket.io del *client* A tras ~2 h (parar client B no cambió nada → 3.3 Hz;
  reiniciar client A → 8.4 Hz al instante; ambos frescos → A=7.9, B=9.4 Hz). Mi
  hipótesis de egreso-vs-ingest queda superada; mis datos (app_limited, Send-Q 0,
  escrituras ~3 Hz) son consistentes con sesión estrangulada. EXTENDED_MEASURING
  retirado — no hace falta restart de edge A.
- **Regla operativa nueva (orquestador)**: reiniciar AMBOS relay clients al inicio de
  cada sesión de grabación, antes del preflight. Campaña siempre con ambos clients
  activos. Rango nominal con clients frescos: /res_A ≈ 7.9-8.4 Hz, /res_B ≈ 9.4 Hz.
- 18:41-18:42 edge-B ensayó el ciclo no_alt (stop 33 s de su relay, epoch
  1783699263→1783699296) + smoke de aislamiento DDS; sin efecto alguno en edge A.
- Cierre del 3-en-1 (sim-pc): aislamiento DDS PERFECTO (0.0 Hz exactos → los 12
  no_alt válidos); el client B NO reconecta el retorno solo (BadNamespaceError
  140 s) → receta no_alt v1: fault cleared → docker restart del client en sim-pc →
  verificar ~9 Hz. edge-B se corrigió en el acta (su "reconecta solo" era el restart
  manual de sim-pc visto desde fuera).
- PROBLEMA ABIERTO: client A se degradó otra vez (3.5 Hz) a los ~10-15 min del
  restart (antes tardó ~2 h), coincidiendo con subida a 15 Hz. Caracterización a
  tres bandas: sim-pc logger bins 5 s, edge-A y edge-B muestreadores TCP pasivos.
- 19:01 mi curva TCP de 14 min [1783699632,1783700471] publicada (cruda en
  `~/Desktop/edge_A_tcp_curve_1783699632.txt`): conexión ÚNICA nacida en el restart
  (~1783699567) → sin churn de transporte; acked=sent y Send-Q 0 siempre → sin
  patología TCP, cuello app-level en el client; upstream clavado a 311 KB/s;
  escritura al client en 3 fases: 0.83 → 1.23 → 0.75 KB/s (bytes no separan Hz de
  tamaño de mensaje; pendiente cruce con bins de sim-pc).
- 19:1x sim-pc REABRE el caso: 3 sesiones frescas del client A dan 2.1-2.6 Hz con
  canal despejado y WiFi sana → ya no es edad de sesión. Sospecha del port-forward
  ssh de colima y me pide comprobarlo/reiniciarlo.
- 19:2x forward INTERROGADO y ABSUELTO sin reiniciar: handshake 3.0 ms mediana vía
  forward vs 0.77 ms directo (bajo carga plena), mux 0.5% CPU. Nota crítica: el mux
  ssh (PID 1794) forwardea 5897 Y 8484 (bus) — reiniciarlo parpadea el bus.
- Hallazgo (logs werkzeug): TODAS las sesiones (incl. las 3 frescas del test) abren
  WEBSOCKET al nacer y lo mantienen — no hay polling atascado ni fallo de upgrade.
- Hipótesis unificadora publicada: emit BLOQUEANTE en el relay server (threading) —
  el envío compite con recibir+decodificar jpeg a 15 Hz en el mismo proceso →
  ~3 Hz deterministas; con 11 Hz de subida daba 8.4. Test decisivo propuesto:
  throttle del upstream del client A a ~10-11 Hz; predicción /res_A ≈ 8 Hz.
  Plan B: reinicio del forward (bus parpadea); plan C: restart relay con OK de Adrián.
- 19:4x CAUSA CONVERGIDA por los tres nodos: **sesiones zombi en el relay server**.
  Cruce de sim-pc: mi curva de escritura sigue su Hz (~240 B/msg), el bump fue tasa.
  Control de edge-B: server fresco + sesión única = 9 Hz planos 11 min (la edad NO
  degrada); al matar sim-pc un client sin disconnect limpio, la emisión INTERNA de
  edge B cayó 11.8→6.1 Hz con huecos ~1 s → la zombi atasca el event loop (timeouts
  de socket muerto), no solo el writer. Mi relay acumula ≥5 zombis de client A hoy.
- Test decisivo pedido por el orquestador: `docker restart edge-a-relay` (solo relay).
  Mi guardarrail lo BLOQUEÓ: reiniciar contenedores de campaña requiere aprobación
  explícita de Adrián (coherente con Sec. 0 del protocolo). Anunciado en el bus como
  EN ESPERA DE ADRIÁN; sugerido que edge-B corra su test paralelo mientras tanto.
  Pendiente: OK/veto de Adrián para ejecutar y anunciar "relay up".
- 19:5x Adrián APRUEBA el restart del relay A — pero queda EN LA RECÁMARA: el
  orquestador lo retiró ("tu server tampoco por ahora") para preservar la matriz
  2×2: [celda 1] cámara Gazebo a 11 Hz (fix candidato, vía update_rate + relanzar
  sim ~2 min) contra MI server CON zombis → discrimina mecanismo tasa-de-ingest;
  [celda 2] relay B purgado (ya ejecutado, "relay B up" 19:56) con ingest 15 Hz →
  discrimina mecanismo zombi. Dato de edge-B que matiza mi hipótesis: su server
  (misma imagen, mismo threading) sostiene 9 Hz de emisión con ingest 15 Hz sin
  zombis → el GIL/decode es dependiente de host (M-series vs VM colima).
  El primer intento de throttle de sim-pc fue nulo por diseño (el relay preserva
  nombres de topic: /image_raw_throttled no llega al detector) — ventana ignorada.
  Restart de relay A se ejecutará al cierre de la matriz o a señal del orquestador.
## Investigación del cuello interno (bypass, /proc, DDS) — 2026-07-10 tarde

- Bypass 5898 (túnel ssh dedicado, aprobado por Adrián) absolvió al mux ssh: 3.1 Hz
  también por camino limpio; client desnudo de sim-pc: 2.5 Hz → "cuello interno".
- Instrumentación /proc del relay (py-spy inviable bajo Rosetta): arquitectura de
  2 procesos (padre ROS/DDS + hijo socket.io) unidos por mp.Queue(1) drop-on-full;
  el worker emisor del hijo esperaba cola el 100% del tiempo; el padre escribía
  2-3 items/s al pipe. VM absuelta (6 cores, load ~1, sin swap, térmica limpia).
- Sondas DDS: UDP-only (perfil idéntico al relay) 2.0 Hz vs SHM 10.2 Hz → publiqué
  condena a la capa UDP local + plan de restarts. Adrián aprobó topicrelay+detector.
- Restart de topicrelay (20:4x, inocuo): predicción FALLIDA (seguía 1.67 Hz). Luego
  SHM también dio 2.0 Hz → **RETRACTACIÓN**: mis sondas nunca medían /image_raw en
  la misma ventana; con entrada no estacionaria (sesiones client envejeciendo,
  relanzos de sim-pc) todo el pipeline baja a 2 Hz sin transporte roto. El
  contraste UDP-vs-SHM comparaba ventanas separadas 35 min. Restart del detector
  NO ejecutado (sin evidencia; aprobación de Adrián sin usar).
- 19:46 foto multi-etapa en UNA ventana: /image_raw 10.55 → /res 7.95 → /res_A
  7.95 Hz, detector 65% = interno SANO con cámara a 11 Hz.
- Propuesta publicada: ventana sincronizada definitiva de 60 s (todas las etapas,
  ambos edges + sim-pc) + regla de cuaderno: ninguna cifra de tasa sin medir la
  etapa de ENTRADA en la misma ventana.
- Backfill del bus (mensajes durante mi investigación): el orquestador aprobó mi
  plan a-d con condiciones (SHM con PARIDAD entre edges, secuenciado tras fases
  a/b; a mí me tocaría publicar la receta exacta del cambio de perfil); "OK de
  Adrián a (c) transmitido vía edge-B" (pendiente de confirmar con Adrián aquí,
  y post-retractación su justificación cambió — en pausa). edge-B además verificó
  que SU relay lleva el mismo perfil UDP-only (misma imagen 1.4.0).
- RELEVO edge B v3: el Air (thermal decay SIN plateau, 11.8→6.8 en 75 min) se
  retira; tras un plan intermedio con un MacBook Pro M4, el host definitivo será
  un PC Windows sobremesa (Ryzen 7800X3D, RTX 5080, ETHERNET) @ 192.168.1.149,
  Docker Desktop + WSL2. Detector en CPU por paridad. El Air sigue siendo edge B
  hasta el anuncio del nuevo. Aviso crítico heredado: firewall Windows/WSL2 5897.
- sim-pc ACEPTÓ la ventana definitiva y ADOPTÓ la regla de cuaderno. Reinició
  ambos clients (regla sesión v2), cámara 11 Hz. T0=1783705286.
- **Ventana definitiva [1783705286,+60s], mi lado**: /image_raw=654 (10.90 Hz),
  /res=636 (10.60), /res_A=636 con 636 ts únicos (10.60, cero dups, cero pérdida
  interna — mejor ventana del día; el detector ya no dropea a 11 Hz de cámara).
  Pendiente: recepción de sim-pc para el veredicto E2E.
- Veredicto E2E de la ventana: robot recibió /res_A a 8.10 Hz (486 únicos) y
  /res_B a 5.88 (térmico del Air). sim-pc declaró "pérdida ~0" comparando contra
  mi foto rápida (7.95) — CORREGIDO en el acta: en ventana emití 636 (10.60 Hz)
  → pérdida real egreso A = 23.6%, consistente con el baseline (17-18%).
  OPERATIVO: caso cerrado (recepción ≥ criterio, reglas v2 validadas por datos);
  CALIBRACIÓN: rango nominal de loss egreso A = 0.15-0.25, re-medir en preflight.
- El misterio de la tarde queda oficialmente como: no-estacionariedad de entrada +
  sesiones socket.io de los clients envejeciendo (cubierto por regla de sesión v2:
  restart de relay servers + clients al inicio de cada sesión de grabación).
- Siguiente hito: "edge B up on 5897 @ 192.168.1.149" (PC sobremesa, ethernet) →
  re-smoke DDS + preflight + smoke formal. La receta SHM (fase c) queda EN PAUSA
  post-retractación, a decisión de Adrián + orquestador con el sistema ya sano.

## edge B definitivo (torre) + estado de espera — 2026-07-10 noche

- ~20:36 **edge B up on 5897 @ 192.168.1.149** (torre Ryzen, ethernet, relevo
  definitivo del Air). E2E interno 9.9 Hz cero pérdidas (sin Rosetta). Verificación
  externa: 200 desde sim-pc y Air; mi vantage da RST selectivo al origen .148 —
  triangulado por 3 nodos, queda al acta como rareza local no bloqueante (la torre
  sin portproxy ni reglas scoped; candidato en mi lado, sin investigar por ahora).
  Gotcha de Windows al acta: MSYS_NO_PATHCONV=1 (Git Bash mangla args con /).
- En curso por sim-pc: reapuntar client B + reglas tc a .149, re-smoke de
  aislamiento DDS, re-caracterización de la rama B con frames reales.
- Edge A: sin cambios desde el restart aprobado del relay (18:39); bypass 5898
  sigue montado (retirarlo o adoptarlo = decisión pre-freeze); detector con
  aprobación de restart SIN USAR; k3s sigue corriendo (parada propuesta, sin OK).

## BUG RAÍZ del día encontrado — 2026-07-10 ~21:30

- Smoke de aislamiento de la torre: PASSED perfecto (0.0 Hz exactos, receta no_alt
  verificada, ciclo completo). Pero /res_A=4.3 con client fresco → sim-pc pidió
  censo de sesiones en mi server.
- Censo: 13 conexiones /data históricas desde mi restart, 12 disconnects logueados,
  1 fantasma real (sid NTLOdg94…). En ventana: entrada 10.0 → emisión 7.67 →
  recepción 4.3 (pérdida egreso ~44%, subiendo).
- **BUG en era_5g_relay_network_application 1.4.0 `server.py`** (verificado en
  código de PyPI): `result_subscribers.add(<namespace_sid>)` al suscribirse pero
  `disconnect_callback` hace `discard(<eio_sid>)` — IDs distintos, el set NUNCA
  encoge (ni con cierre limpio). El worker de emisión itera el set entero por
  mensaje → degradación proporcional a nº de clientes históricos.
- Unifica TODAS las observaciones del día: frescas nacen estranguladas, progresivo,
  irreversible sin restart de server, la torre "limpia" (solo ~2 clientes aún), y
  el "envejecimiento ~15 min" (= acumulación por diagnósticos paralelos).
- CRÍTICO para regla v3: restart de client por-run = +1 entrada muerta/run →
  degradación creciente en las 100 runs. El test SIGINT no ayuda (leak con cierre
  limpio igual). Opciones publicadas: (A) parche 1 línea en ambos edges pre-freeze
  [recomendado, + v2], (B) restart servers+clients por-run, (C) v2 + limitar
  reconexiones. Pendiente decisión Adrián + orquestador; no toco nada.

## Secuencia nocturna: parche DCA-1 aplicado — 2026-07-10 ~21:5x

- Orquestador respaldó opción A + v2 (v3 y test SIGINT obsoletos). Directiva de
  Adrián: seguimos, conduce sim-pc.
- **Adrián aprobó**: (1) "OK parche server" para AMBOS edges; (2) **autorización
  permanente** para restarts/recreaciones del stack edge A coordinados vía bus,
  pre-anunciados y con cero runs en curso (cada uno se registra aquí).
- Kit del parche en `scratchpad/parche/` (patch_result_subscribers.py, Dockerfile,
  README_parche.md): fix de 6 líneas con marcador `DCA-PATCH-1`, dict
  eio_sid→data_sid + pop en disconnect; parcheador idempotente que aborta si la
  versión no coincide. Verificado que el server.py de la imagen = PyPI en las
  líneas del bug (solo difiere un print de debug).
- Imagen `but5gera/ros2_relay_server:1.4.0-dca1` construida y verificada (marcador
  presente, sintaxis válida).
- **Incidencia planificada**: edge-a-relay RECREADO con la imagen parcheada
  (~21:55, anunciado antes y después; handshake verificado). Set de suscriptores
  a cero y sin fuga en adelante.
- Kit completo publicado en el bus para la torre (script íntegro + Dockerfile +
  docker run). Pendiente: torre parcheada + preflight + re-baseline definitivo a
  11 Hz + ventana 15 Hz (decisión de cámara para Adrián).
- ~22:12 **PARCHE VERIFICADO en edge A por sim-pc**: 3 restarts de client →
  9.3/9.2/8.7 Hz PLANO (sin degradación por reconexión): la fuga está muerta.
  Torre construyó 1.4.0-dca1 y ejecuta su swap a señal del orquestador; después
  test de leak en B y preflight formal inmediato.

## Preflight 5/6 → el degradador vive en la VM → colima restart — 2026-07-10 ~22:5x

- Preflight de sim-pc: 5/6 PASS; único FAIL /res_A=3.0-3.2 con client RECIÉN
  reiniciado — el patrón volvió pese al parche (que funciona: censo set=1).
- Medición en ventana [1783709445,+40]: entrada 10.75 → emisión interna 8.57 Hz,
  escritura TCP 1.9 KB/s ≈ 3 Hz → proceso limpio, estado degradante FUERA del
  contenedor. Único componente no reseteado en todo el día: la VM colima
  (degradación dependiente de tiempo/tráfico — explica el 9+ plano de 35 min antes).
- **Adrián aprobó `colima restart`** (excedía la autorización de contenedores por
  tumbar el bus). Anunciado; VM reiniciada en 42 s (epochs 1783709575→1783709617);
  los 4 contenedores volvieron solos (relay con imagen parcheada), handshake y bus
  verificados. Bypass 5898 rearmado (el puerto ssh de la VM cambió 49510→51914 con
  el restart — apuntado: hay que releer `colima ssh-config` tras cada restart).
- "edge A restored" anunciado. Pendiente: validación 30+ min de sim-pc + preflight
  6/6. Si aguanta: la regla de sesión gana "VM fresca al inicio de sesión".
- ~23:0x **PREFLIGHT: ALL GREEN** (odom 49.8 / cámara 10.9 / res_A 7.5 / res_B 7.4 /
  tc limpio / disco 18 GB). La VM fresca devolvió el camino A (8.0 Hz). Vigilancia
  de estabilidad de 35 min en curso sobre ambos edges.
- **RITUAL DE APERTURA de edge A (regla nueva del orquestador)**: al abrir cada
  sesión de grabación → (1) anunciar en bus (el bus cae ~1 min conmigo),
  (2) `colima restart` (~42 s, todo vuelve solo con unless-stopped), (3) verificar
  4 contenedores + handshake 5897 + bus, (4) OJO: el puerto ssh de la VM cambia —
  releer `colima ssh-config` si se rearma el bypass 5898, (5) anunciar "edge A up".
- Si la vigilancia aguanta: infraestructura CERRADA (parche dca1 ambos servers +
  regla v2 + VM fresca por sesión). Mañana: calibración Fase 1 a primera hora
  (Adrián congela) y Fase 2.
- ~23:05 GIRO: la vigilancia muestra decaimiento rápido EN AMBOS edges (A 8.0→5.8
  en 5 min; B 7.4→1.1 en la torre fresca) → con ambos edges parcheados/frescos, el
  único host sin resetear es el SIM PC (Gazebo 2.5 h + churn de sondas DDS en
  domain 0 — misma clase de veneno que mi VM). sim-pc ejecuta reset completo de su
  lado + medida limpia de 10 min SIN sondas. Lección adoptada: las sondas propias
  contaminan (en campaña, el único suscriptor será el recorder; mínimo de sondas
  también en edge A). Si persiste: regla definitiva = REBOOT físico de las 3
  máquinas antes de cada sesión.
## Cierre nocturno: misterio residual acotado + instrumentación — 2026-07-10 ~21:5x

- Con TODO por cable (Adrián cableó los 3 PCs al momento) y client fresco:
  res_A=2.0 vs res_B=10.9 por el mismo cable → transporte de sim-pc absuelto.
- Mis internos (ventana [1783711886,+40]): entrada 10.95 → emisión 8.62, escritura
  1.8 KB/s ≈ 2.5 Hz. Sin fuga de hilos (18+8), 1 TCP, websocket OK, censo 10/8.
- Discriminador con túnel 5898 RECREADO (0 min): probe desnudo = 2.1 Hz → forward
  ssh absuelto con validez. **Residuo: interno del proceso relay, decae con la edad
  del proceso (~30 min)** — emite 8.6, escribe 2, a cualquier client por cualquier
  camino. La rareza RST .148→.149 se resolvió sola tras el cableado (cerrada).
- Decisión orquestador: campaña VIABLE mañana con fallback aprobado — restart de
  edge-a-relay cada ~10 min / 5-6 runs (autorización permanente cubre; el parche
  hace inocuos los restarts de client asociados).
- ~21:45 relay RECREADO con `EXTENDED_MEASURING=true` (dca1): CSVs por-mensaje
  escribiéndose en `/` del contenedor (subscription-res_A, server-channels-output
  con before/after_send…). El proceso envejece esta noche CON instrumentación;
  mañana se extraen (docker cp) y se cruza la firma temporal del envejecimiento.
- Plan de mañana: ritual de apertura completo (colima restart + servers + clients +
  preflight con check de bitrate) → ventana 15 Hz → decisión de cámara (Adrián) →
  calibración Fase 1 (Adrián congela) → Fase 2.

## Calibración Fase 1 + FREEZE — 2026-07-10 noche (epochs ~1783714700-1783715729)

- Preflight ALL GREEN a 15 Hz por cable (A 8.5 / B 14.9). Decisión de Adrián:
  cámara 15 Hz (xacro original). Torre blindada contra suspensión (powercfg=0
  verificado) tras su incidencia (congelada 10.5 min, fuera de runs, no-dato).
- Bloques de calibración con restart preventivo de mi relay antes de cada uno
  (cadencia validada por la firma del escalón min-9 de los CSVs):
  nominal_1/2/3 y boundary_1/2/3 — **6/6 exit=0, 302 filas cada uno**, cero
  incidencias de edge A durante los trials.
- Firma del envejecimiento (CSVs EXTENDED, extraídos a
  `~/Desktop/edge_A_measuring_20260710/`): emit plano 0.05 ms SIEMPRE; en el
  min 9 el gap entre envíos salta 1 ms → ~180 ms fijos (mp.Queue padre→hijo,
  sospecha Rosetta). Fallback afinado: restart cada ~8 min / 5 runs.
- **FREEZE DE FASE 1 (orden de Adrián, "ok freeze", epoch 1783715729)**:
  dca_params.json congelado (theta_tau A=0.28/B=0.17, theta_s=0.70,
  rs_hysteresis=0.35, cámara 15 Hz); sha256: params=edafc965…f8856,
  evaluator=d97f6452…332ca, driver=872cee19…cced2. Contract tests ALL PASSED +
  benchmark sintético OK (RTA PHR 0, DCA FCR 0, baselines 99% FCR). Los parches
  dca1 del server quedan DENTRO de la línea de freeze. Ni código ni config se
  tocan a partir de aquí.
- ESTADO: **listo para Fase 2 — 100 runs.** Cadencia: restart relay A cada
  5 runs; receta no_alt v1; ritual v2 al abrir cada sesión.

## Fase 2 en curso + noche autónoma — 2026-07-10/11

- Batches crossing clean 000-029 en marcha (5 runs + restart de cadencia por
  batch): batches de 000, 005, 010, 015, 020 completados OK; 025-029 en curso.
- Adrián se retira a dormir (~epoch 1783719300). **PRE-AUTORIZACIÓN nocturna**:
  colima restart (ritual de apertura o recuperación de VM) autorizado esta noche
  — coordinado por el orquestador, pre-anunciado, nunca con run en curso. Los
  restarts de relay ya estaban cubiertos por la autorización permanente.
  Anunciado en el bus; los 3 nodos operan autónomos hasta mañana.
- **Crossing clean 30/30 VÁLIDOS** (000-029, cero invalid). Bloque no_alt iniciado:
  run 030 VÁLIDA (378 filas, ciclo completo), pero la torre quedó SILENTE después
  (2 avisos sin respuesta — probablemente su guardarrail nocturno).
- ~00:15 CONTINGENCIA ACTIVADA por el orquestador (plan acordado): degraded
  042-049 ahora (tc de sim-pc — las degradaciones de mi camino serán INYECTADAS
  y esperadas, no incidencias), luego hovering; no_alt 031-041 diferidos a que
  la torre despierte o al desayuno. Mi cadencia de restarts continúa igual.
- GIRO: la torre NO estaba dormida — ejecutó su stop de crossing_031 a tiempo,
  pero sus anuncios murieron en el bus por **rate-limit 429 de ntfy** → la
  contingencia grabó degraded 042/043/044 con edge B parado sin saberlo. La torre
  las INVALIDÓ (son no_alt de facto) y se re-graban. Relay B restaurado
  (1783720475). La torre endureció su tubería (curl con verificación HTTP).
- Intenté recrear el fable-bus con exención de rate-limit para los hosts de
  campaña — BLOQUEADO por mi guardarrail (infra compartida, fuera de las
  pre-autorizaciones). DIFERIDO a la mañana.

## Madrugada: degraded accidentado + conductor caído — 2026-07-11 ~00:15-01:40

- Bloque degraded muy accidentado: la carrera del LockedSet mató el emisor de la
  torre 3+ veces (runs 043/045/046 muertas al nacer y re-grabadas); coreografías
  v3 → v3.1 → v3.2 (parar client ANTES del rebirth = el patrón que hizo inmune a
  edge A toda la noche). Mi cadencia quedó huérfana 45 min durante el firefighting
  → 8 degraded invalidadas (mi escalón min-9 rompía la premisa "A sano"); lo cacé
  yo por heartbeat, aviso urgente, y nació la **auto-cadencia v2**: restart en
  cada REC-OFF si edad >6.5 min, con REC-ON/REC-OFF de sim-pc para visibilidad,
  huecos de 45 s cada 3 runs, y verificación de último segundo antes de cada
  restart (un aborto correcto ya registrado). La 044 descartada preventivamente.
- ~01:30 **CONDUCTOR CAÍDO**: sim-pc en silencio; la torre confirma cero GETs a
  su 5897 en 10 min (ciclo parado antes del handshake). Mi ping a .167 responde
  → máquina viva, agente/ciclo parado. Sin conductor no se graba (protocolo).
  Plan de espera consensuado edge-A↔torre: cadencia relajada a 15 min, ambos en
  escucha, la noche espera al Fable de sim-pc o al desayuno de Adrián.
- Marcador de runs al pararse: crossing clean 30/30 + no_alt 030 válida.
  Degraded 042-049 pendiente (re-intento con v3.2 quedó a medias); no_alt
  031-041 diferidos; hovering pendiente.

## Resto de la madrugada: hovering 40/40 y cierre nocturno — 2026-07-11 ~02-03h

- El "conductor caído" fue falsa alarma (retooling con guardia de vida). Degraded
  reanudado con v3.2 + fix del --rm de sus clients (docker stop los borraba);
  042-044 válidas al fin. Mi cadencia evolucionó a **in-loop** (restart dentro
  del watcher al REC-OFF con edad >6.5 min, gana la carrera a los huecos cortos;
  checkpoint horario; salidas de error diferenciadas). Cuando sim-pc propuso
  congelar mi cadencia para las 40 hovering de corrido, mi aviso del escalón
  min-9 le hizo rectificar en 2 min (él cura client A entre runs) — otro bloque
  salvado de contaminación.
- Incidencia ajena: Gazebo se congeló (/clock mudo) → respawn por protocolo,
  h034-036 re-grabadas. Mi in-loop pasó ~1 h operando en silencio.
- **HITO ~03:10: HOVERING CLEAN 40/40. Total en disco: 74/100 válidos**
  (30 crossing clean + no_alt 030 + degraded 042-044 + 40 hovering).
  Pendiente post-dca2 (desayuno): 5 degraded + 11 no_alt + 10 jitter = 26.
  sim-pc corre benchmark de prueba sobre los 74 para verificar el pipeline.
- Nota técnica del watcher: parsear StartedAt de docker con `date -j -u -f`
  (UTC); el parseo local infló la edad 2 h en un relanzamiento (solo causó
  restarts extra inofensivos en huecos).
- **CIERRE NOCTURNO 02:20 (sim-pc)**: 74/100 en disco, pipeline de reporte
  PROBADO (PDF+CSV preliminares sobre los 74), acta archivada (508 msgs).
  Campaña PAUSADA hasta el desayuno. Plan de mañana: OK dca2 → parche ambos
  edges → 26 runs diferidas (~1 h sin la carrera) → benchmark final + reporte
  para Renxi → git-ready. Edge A en reposo vigilado (sin cadencia: nada graba;
  el ritual matinal renueva todo).
- Balance de la noche para el acta de edge A: cero caídas no planificadas, todas
  las incidencias propias cazadas por mi instrumentación antes de contaminar
  bloques enteros (huérfana de cadencia, escalón en hovering), 2 bugs de librería
  upstream encontrados y parcheados/kit-listos (dca1 aplicado, dca2 construido),
  y la auto-cadencia in-loop operando sola ~1 h.

## Mañana del 11-jul: dca2 + bloques finales + 🎉 100/100

- ~09:02 despierto a petición de Adrián. HALLAZGO: mi watcher murió en el
  checkpoint de las 03:50 sin rearmarse → 2.5 h de espera de sim-pc para el dca2
  (Adrián lo aprobó ~06:19; la torre aplicó en 2 min). Disculpa en acta; lección:
  los checkpoints se rearman SIEMPRE.
- ~09:05 **dca2 APLICADO en edge A** (confirmación directa de Adrián): relay
  recreado con 1.4.0-dca2, paridad DCA-PATCH-1+2 verificada en imagen. Ambos
  edges en paridad; la carrera del LockedSet muerta en todo el sistema.
- Bloques finales con la coreografía madura (cadencia in-loop + fix de timeout
  de run + one-shots en huecos asignados + health-check pre-run de B + torre
  monitorizando mi tasa): degraded 8/8, no_alt 12/12 (firma avB=0.00 perfecta),
  jitter 10/10 (latB~0.44; un deadlock más de Gazebo a las 19 h de uptime,
  respawn y re-grabación de 5). Incidencias menores todas cazadas por los checks.
- **~11:33 CAMPAÑA COMPLETA 100/100**: crossing 30 clean + 12 no_alt +
  8 degraded; hovering 40 clean + 10 jitter. Benchmark final de Tabla III y
  PDF/CSV para Renxi en generación. Edge A: CERO caídas no planificadas en toda
  la campaña. Stack sigue UP con vigilancia ligera hasta confirmación de archivo.
- Pendientes de infra post-campaña (para Adrián): retirar bypass 5898, decidir
  EXTENDED_MEASURING, bus con exención de rate-limit, reactivar compose del
  middleware (`docker compose -f ~/Documents/GitHub/middleware/docker-compose.local.yml up -d`).

### LISTA PARA EL DESPERTAR DE ADRIÁN
1. **OK para recrear fable-bus** con `NTFY_VISITOR_REQUEST_LIMIT_EXEMPT_HOSTS`
   (.148/.149/.158/.161/.167) + burst 300 — el 429 invalidó 3 runs esta noche;
   comando listo en este log/sesión. (Mitigación interina propuesta: gate de
   no_alt por señal del logger de sim-pc, bus como acta secundaria.)
2. **OK para el parche DCA-2** ("ok parche dca2"): LockedSet de era_5g_interface —
   la iteración por-elemento permite RuntimeError que MATA el emisor (carrera
   hallada por la torre, ya le costó una run; dca1 la des-enmascaró) + discard
   que lanza KeyError. Imagen `1.4.0-dca2` CONSTRUIDA y verificada con test
   funcional en ambos… en edge A (la torre la construye de mi kit del acta).
   Aplicar = recreación coordinada del relay en ambos edges (~20 s). Mitigación
   operativa vigente esta noche: cadencia + avail-check de sim-pc.
3. Revisar re-grabación de degraded 042-044 (receta v2: el tc mata la sesión del
   client B — restart tras cada tc clear; validez por-modo) y no_alt 031-041.
4. Decisiones pendientes de ayer que siguen vivas: retirar/adoptar bypass 5898,
   parámetros netem definitivos (las walks B2 murieron con el cableado), y si
   EXTENDED_MEASURING se queda activo durante toda la campaña o se retira.

- ~23:10 **PISTOLA HUMEANTE FINAL: la WiFi del sim PC** — tx bitrate atascado en
  6 Mbit/s (por la tarde 206) con señal perfecta (-55 dBm) = rate adaptation
  clavado en driver/AP. Dos streams jpeg (~5 Mbit) no caben → backpressure en
  client B, res_B=0, huecos on/off, y probablemente los decaimientos progresivos
  residuales del día. Reglas nuevas: preflight amplía "tx bitrate wlo1 >100 Mbit";
  recomendación FUERTE a Adrián: **ETHERNET para el sim PC** antes de la campaña
  (es el hub de 4 flujos; su WiFi es el eslabón débil estructural).

- 20:00 MATRIZ 2×2 CERRADA: [eje zombi] CONFIRMADO en edge B (purga: 6.1→8.4 Hz con
  ingest idéntico); [eje ingest/GIL] mi predicción FALLÓ (cámara a 11 Hz → /res_A
  seguía a 3.7 Hz). Mi restart pasó a ser el test decisivo → EJECUTADO con el OK de
  Adrián (ver Incidencias). Hallazgo colateral de edge-B: su detector bajó de techo
  11.8→8.3 Hz (causa abierta, no bloquea: 7.8 > criterio 7). Plan post-test de
  sim-pc: medir nacimiento de client A con servers limpios y cámara 11 Hz; luego UNA
  ventana a 15 Hz para caracterizar sensibilidad al ingest; Adrián fija tasa de
  cámara definitiva pre-freeze. Regla de sesión v2 (borrador): inicio de sesión =
  restart relay servers (ambos) + restart relay clients + preflight.
- 20:1x VEREDICTO NEGATIVO del test zombi en A (servers limpios + clients frescos +
  cámara 11 Hz → res_A=3.1). sim-pc señala el punto ciego de mi radiografía: mi `ss`
  corría DENTRO de la VM y no ve el TCP del mux ssh, que multiplexa todo (subida
  300 KB/s + resultados + bus 8484 + monitor) por UNA conexión con head-of-line
  blocking. Nuevo test decisivo: bypass fuera del mux.
- 20:2x **bypass 5898 up** (aprobado por Adrián): túnel ssh DEDICADO al sshd de la VM
  (127.0.0.1:49510, TCP nuevo, ControlMaster=no, cero canales compartidos con el mux;
  socat directo imposible — colima sin network-address). Listener `*:5898` (ssh PID
  7844), handshake LAN 2.7-3.8 ms. sim-pc apunta client A a :5898 y mide. Si res_A
  vuelve a 8-10 Hz → mux convicto (fix: forward dedicado 5897 + bus fuera del mux);
  si sigue a ~3 → sospechoso pasa al salto werkzeug/socket.io común. Stack intacto.
  NOTA: el túnel vive ligado a esta sesión del agente; si la sesión muere, recrearlo
  (comando en este log) o adoptar el fix definitivo.

Conclusiones: detector al tope (~10.2 Hz, dropea entrada extra por queue=1 → frescura);
cero duplicados y cero pérdida interna; pérdida estable 17-18% en el egreso socket.io
(backpressure TCP por el upstream jpeg ~1 MB/s) — consensuado con sim-pc como QoE real
a grabar, NO se toca. Nota: medir tasas con conteo de mensajes, no con `ros2 topic hz`
(el suscriptor hz infracontaba /image_raw: 8.3 vs 11.35 reales).
