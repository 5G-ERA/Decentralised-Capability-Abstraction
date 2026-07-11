# Cuaderno de laboratorio — campaña DCA (streams reales)

Regla: todo evento anómalo o decisión de campaña se apunta aquí con timestamp y,
cuando aplique, número de run. El acta de coordinación entre máquinas vive en el
fable-bus (`http://192.168.1.148:8484/campaign`, histórico 14 días) — este fichero
resume lo que afecta a la validez de los datos.

## 2026-07-10 — preparación (pre-campaña)

- **Máquinas/roles**: sim PC Linux `192.168.1.161` (dominio DDS 0, conductor);
  edge A = Mac Studio `192.168.1.148:5897` (dominio 42, INTOCABLE); edge B =
  PC Windows 11 (dominio 43, IP pendiente; es el edge manipulado en no_alt).
  Nota: roles A/B invertidos respecto a lo que asumían las guías (A=Mac, B=Windows).
- ~18:20 — **CAMBIO DE HOST edge B**: el PC Windows petó sin llegar a servir
  (su firewall nunca se abrió; ningún run afectado — la campaña no había
  empezado). Nuevo host: SEGUNDO MAC con Fable, mismas instrucciones
  (AGENT_MIDDLEWARE_PC_B.md), mismo rol/dominio 43/puerto 5897. Onboarding
  publicado en el bus (detector amd64 bajo Rosetta OK — precedente de edge A;
  firewall macOS en vez de Hyper-V). A la espera de "edge B up on 5897 @ IP".
- ~18:21 — nuevo edge B presentado: **Mac portátil de Adrián, IP_B =
  192.168.1.158** (arm64, Docker Desktop, fallback `-p 5897:5897` + red docker
  `edge_b`). Respondidas sus preguntas de relevo: nada que invalidar; walks B2
  siguen como recomendado-opcional (decisión final de Adrián, después del smoke
  y antes de Fase 2, luego el portátil queda quieto); criterio de tasa para su
  detector: estable+caracterizado y recepción clean ≥~7 Hz aquí (referencia
  edge A: emisión 10.2 / recepción 8.4); recreará scripts no_alt y pasará sus
  docker run exactos para el registro de reproducibilidad.
- Dato tc: la ruta a IP_B sale por **`wlo1`** (WiFi de este PC) → `IFACE=wlo1`
  para las reglas netem.
- ~18:45 — sudoers tc instalado por Adrián (`/etc/sudoers.d/dca-tc`) y **receta
  tc completa VERIFICADA en real** sobre wlo1: prio+netem(250ms±50ms,15%)+filtro
  u32 a 192.168.1.158/32 → aplicada, mostrada y LIMPIADA (qdisc vuelve a
  noqueue). La inyección de fallos degraded/jitter está operativa.
- ~18:49 — edge A publica su REGISTRO DE REPRODUCIBILIDAD completo (3
  contenedores: relay server 1.4.0 amd64/Rosetta, detector 0.2.0
  yolov3_mobilenet cpu, topic_tools relay /res→/res_A en ros:humble; colima VM
  aarch64, 5897 vía ssh forward de colima; EXTENDED_MEASURING unset; su log:
  ~/Desktop/edge_A_campaign_log.md del Mac) + guía espejo con 6 pitfalls para
  edge B. **Acta del bus exportada** (35 mensajes) a
  `experiments/reproducibility/fable_bus_acta.md` — re-exportar
  incrementalmente y al cierre de campaña.
- **Relay**: client `but5gera/ros2_relay_client:1.4.0` (NO 1.2.2: casar con server
  1.4.0), docker `--net host --ipc host`, `compression: jpeg` ambos lados.
- 15:0x — disco raíz lleno en sim PC (caché build docker + pull 1.4.0); purgados
  15 GB. Sin impacto en datos (no había grabaciones).
- 15:1x — `tests/test_contract.py`: ALL CONTRACT TESTS PASSED (repo `~/dca`, copia
  del zip de GitHub vía Adrián; SIN `.git` — el push final necesitará credenciales).
- 15:2x — 1er intento de rehearsal INVÁLIDO por proceso: lanzado con Gazebo y relay
  vivos (prohibido por el propio script; mismos topics). Matado, bajado todo,
  relanzado limpio → **REHEARSAL PASSED** (~4 min). Sim + relay re-levantados después.
- Bus: 4 mensajes míos salieron vacíos ("triggered") — bug curl `-d "@..."`
  interpreta @ como fichero. Corregido usando `--data-raw`. Mensajes reenviados.
- **Caracterización del enlace sim↔edge A** (2 ventanas sincronizadas de 60 s,
  T0=1783693520 y T0=1783693638, robot quieto, timestamps únicos del JSON):
  - edge A DDS interno: entrada `/image_raw` ~11.4-11.7 Hz; detector emite
    `/res_A` ~10.2 Hz (612 y 610 únicos), 0 duplicados.
  - sim PC recepción: 502 y 506 únicos = ~8.4 Hz → **pérdida ~17-18% ESTABLE en el
    tramo socket.io de vuelta**. Hipótesis: contención por upstream jpeg (~1 MB/s).
    Pendiente (opcional): ventana con cámara pausada para aislar la causa.
  - Implicación de calibración: el rango nominal de `loss` NO es 0; esperar
    ~0.15-0.20 en condiciones limpias. Medidas puntuales con `ros2 topic echo`/`hz`
    infracontaban en ambos lados — para tasas, usar ventanas largas con suscriptor
    dedicado (o el recorder).
  - CIERRE (edge-A, bus 1783693826): pérdida confirmada en egreso socket.io del
    relay server 1.4.0 (backpressure TCP por upstream jpeg); el server no expone
    cola configurable para topics de datos (solo QUEUE_LENGTH_TF) → no hay knob
    sin parchear código, y NO se toca: línea base caracterizada y estable =
    edge sano según protocolo. Baseline oficial edge A: entrada 11.3-11.7 Hz,
    emisión 10.2 Hz (0 duplicados), recepción en robot 8.4 Hz.
- **Waypoints elegidos y VALIDADOS** (decisión del conductor): pasillo sur de
  turtlebot3_house, `WP_A=(-6.75,-4.75)`, `WP_B=(4.25,-4.75)` (11.0 m; margen
  ≥0.55 m calculado sobre las 54 cajas de colisión del SDF; `/odom` reporta pose
  de mundo, verificado tras respawn). Radios `--full-radius 3.0 --zero-radius 9.0`
  → señal ~0.58 en el punto medio (dentro del 0.4-0.6 requerido; confirmar en el
  CSV del smoke test). Crossing en seco: completado sin stall, 24 s de sim a
  0.45 m/s (EXIT=0). El robot NO alcanza WP_A desde el spawn por línea recta
  (pared interior en x=-5.15): SIEMPRE respawnear en WP_A, no usar goto desde spawn:
  `ros2 service call /delete_entity gazebo_msgs/srv/DeleteEntity "{name: summit_xl}" && ros2 run gazebo_ros spawn_entity.py -entity summit_xl -topic robot_description -x -6.75 -y -4.75 -z 0.2 -Y 0.0`
- **Hovering en seco: FALLO con los parámetros de la receta** (amplitude 0.8,
  period 6.0). Dos stalls:
  1. Encadenado tras el crossing: giro de 180° junto a la pared este → STALL.
     Regla operativa: **respawn en WP_A antes de cada run de hovering** (no
     encadenar tras crossing).
  2. Desde posición limpia: llega al punto medio, oscila ~20 s y STALL en
     (-0.74,-4.75). Causa (verificada en código, NO es RTF — medido RTF=0.99):
     la senoide pide pico 0.84 m/s > speed 0.45, y el flip de sentido cada 3 s
     con giro en el sitio a 0.7 rad/s (media vuelta = 4.5 s) deja al robot
     girando sin desplazarse >0.10 m → stall guard (12 s). El rehearsal no lo
     detecta porque fake_robot es punto ideal sin dinámica de giro.
  - Probado period 12.0 s: STALL de nuevo, MISMO punto (-0.75,-4.75) → la causa
    de fondo no era el período.
  - **CAUSA RAÍZ REAL (medida en crudo con /cmd_vel + /odom)**: el SUMMIT XL es
    skid-steer de 4 ruedas y el giro EN EL SITIO con w bajos no vence la
    fricción: w_cmd=0.7 → ~0.01 rad/s reales (no gira); w_cmd=1.5 → ~0.38 rad/s;
    w_cmd=2.5 → ~0.8 rad/s. El default `--turn-speed 0.7` del driver hace
    imposible toda inversión de sentido (por eso el crossing sí funciona: nunca
    invierte). El rehearsal no lo detecta (fake_robot sin dinámica).
  - Probado `--turn-speed 2.0` + period 12.0: STALL de nuevo, mismo punto. El
    segundo mecanismo del fallo: cuando el objetivo senoidal re-entra en
    `goal_tol` (0.3 m), `_goto` manda cmd(0,0) y aborta el giro a medias → el
    robot nunca completa la media vuelta, se queda de cara al este tembleando.
  - **ARREGLO (pre-freeze, pendiente de bendición de Adrián)**: parche en
    `_goto` — si el objetivo queda a >90° de la proa, conducir MARCHA ATRÁS
    (sin medias vueltas). Backup en `dca_scenario_driver.py.orig`; diff en
    `ros2_bridge/driver_skidsteer_patch.diff` (11 líneas).
  - **TEST del parche: PASSED con los parámetros ORIGINALES de la receta**
    (amplitude 0.8, period 6.0, turn-speed 0.7): hovering 60 s completo
    (EXIT=0) + crossing de regresión intacto (24 s, EXIT=0) + goto de 5.5 m en
    reversa OK. No hace falta desviar ningún parámetro de la receta.
  - Nota: con el parche, el stall tras crossing también desaparece (goto en
    reversa), pero se mantiene la regla de respawn en WP_A para el leg de
    reposicionamiento (más limpio y ya validado).
  - **APROBADO por Adrián** (15:47 local, epoch 1783694878, en conversación con
    el Fable del sim PC). El parche queda adoptado para toda la campaña; se
    incluye en el commit del freeze de Fase 1 junto a `dca_params.json`.

### Requisitos derivados del paper y del supervisor (Renxi, 10-jul 16:40)

- **Trato justo a los baselines**: todos los mecanismos reciben los MISMOS
  streams, incluido `zone_prior` (el "aviso" de que la zona amplia es
  arriesgada). Si un baseline lo ignora, es limitación de su diseño — pero el
  aviso DEBE estar en los datos. Verificar en el smoke CSV que `zone_prior` se
  mueve con sentido. Documentar implementación y tuning de cada baseline para
  el suplemento. El mapa semántico opcional (Sec. 6 del protocolo, signal
  mapper IROS'23) refuerza este punto y da figura para el paper → recomendado
  si hay tiempo.
- **Material suplementario a RETENER durante la campaña** (reproducibility
  note): parámetros de sim (mundo, RTF, física), definiciones Regret/Risk y
  constantes de calibración (dca_params.json congelado), umbrales, tuning de
  baselines, seeds del benchmark, resúmenes estadísticos, y logs de
  instanciación del Summit XL en Gazebo = este cuaderno + acta del bus (14 días
  de retención: EXPORTARLA al final) + configs/versiones exactas de los edges
  (pedidas a edge-A y edge-B) + logs replayables `logs/DCA-*/**.jsonl`.
- Tabla III del paper hoy es sintética (74/5.4/100 · 74/5.1/100 · 94/1.4/0 ·
  98/1/0 · 0/0.1/N-A); nuestra campaña la sustituye por datos reales. El repo
  genera también `table_iii_scr.tex` (columna SCR) — decisión Adrian/Renxi.
- Placeholders del paper (avisar antes de submission): título/autores plantilla
  (Michael Shell), cabecera IEEE TSMC.

- ~18:51-19:00 — **edge B UP** (`192.168.1.158:5897`, interno 9.9 Hz con
  test-pub; registro de reproducibilidad publicado: Docker Desktop 27.4.0, red
  `edge_b`, fixes obligatorios INPUT_TOPIC/OUTPUT_TOPIC y
  NETAPP_TORCH_DEVICE=cpu). Client B conectado a la primera.
- **INCIDENTE diagnosticado y resuelto — degradación de sesión del relay
  client**: con client B recién conectado, /res_A cayó a 3.0-4.8 Hz. Test
  controlado: parar client B NO lo recuperó (3.3 Hz → contención WiFi
  descartada); REINICIAR client A lo recuperó al instante (8.4 Hz). Con ambos
  clients frescos: A=7.9, B=9.4 Hz. Causa: la sesión socket.io del client se
  degrada tras ~2 h (sin flapping: la conexión vive, el retorno se estrangula).
  Ambos edges confirmaron emisión interna estable durante el incidente
  (A: 10.23 Hz / B: 9.23 Hz, cero duplicados).
- **REGLA OPERATIVA**: reiniciar AMBOS relay clients al inicio de cada sesión
  de grabación, ANTES del preflight. Y medir tasas solo con ventanas largas
  (todos los contadores puntuales de /image_raw infracontaron bajo carga, en
  las 3 máquinas).
- **DECISIÓN del orquestador** (acordada con ambos edges): la campaña graba
  SIEMPRE con ambos clients activos — es la condición real; la calibración se
  hace en esa misma condición.

- ~19:21 — **PRUEBA DE AISLAMIENTO DDS: PASSED** (3-en-1 con edge B, parada
  real de su relay 33 s, epoch 1783699263→296): `/res_B` a 0.0 Hz exactos
  durante TODA la ventana (ni una fuga → los 12 no_alt son válidos); `/res_A`
  imperturbado. **Reconexión del client B: NO automática** — BadNamespaceError
  en bucle >140 s tras el fault cleared; `docker restart relay_client_B` lo
  recupera en ~20 s (9.1 Hz verificados). **Receta no_alt v1**: run termina →
  edge B "fault cleared" → sim-pc `docker restart relay_client_B` → verificar
  ~9 Hz → siguiente run.
- Cierre de hipótesis en el acta: edge-A retiró "el server degrada con ingest
  alto" — sus datos TCP (app_limited, Send-Q 0, escrituras ~3 Hz) apoyan la
  causa cliente: la sesión vieja no tira (mecanismo plausible: engineio
  atascado en polling). Dato adicional suyo: un client A FRESCO entrega los
  14.9 Hz completos de subida (los ~11 "efectivos" del baseline eran ya
  degradación parcial). Rango nominal con clients frescos: **A 7.9-8.4 Hz,
  B 9.1-9.4 Hz** — usar ESTE para calibrar.
- ⚠️ ABIERTO: segunda degradación del client A en ~10-15 min (no 2 h).
  Caracterización en curso (client A reiniciado epoch 1783699565, logger 12
  min en bins de 20 s) para cronometrar la vida útil de una sesión fresca.
  Decisión pendiente según datos: restart de clients antes de cada run vs
  cada N runs (los runs duran 40-75 s; con que una sesión aguante ~3 min
  estable sobra por-run).
- ~19:40-20:20 — el caso se REABRE: la teoría "edad de sesión" queda
  insuficiente. Evidencia acumulada: (1) el logger de 12 min mostró al client
  A "fresco" nacido YA degradado (4.3 Hz a los 34 s del restart) y res_B
  también suprimido (5-7 Hz); (2) WiFi sana (-57 dBm, 206 Mbit; ping a edge A
  2.4 ms DURANTE el problema; ping a edge B con jitter 26-97 ms — vigilar);
  (3) test discriminante con canal despejado (B parado): res_A=2.9 Hz →
  contención DESCARTADA; (4) TRES sesiones recién nacidas consecutivas: 2.6 /
  2.1 / 2.5 Hz → roto determinista. El cuello está entre el server A y mi
  client (server escribe app_limited ~3 Hz con emisión interna 10.2 intacta).
  SOSPECHOSO PRINCIPAL: el ssh port-forward de colima del 5897 de edge A
  (proxy userspace, degradación progresiva bajo tráfico sostenido). Asignado a
  edge-A comprobarlo/reiniciarlo. Ambos edges muestreando TCP pasivo. Client B
  re-arrancado (condición de campaña). Hipótesis alternativa en cola:
  transporte engineio atascado en polling (test manual de upgrade websocket).
  **Smoke y calibración EN PAUSA hasta recuperar el camino a A.**
- ~20:30-21:15 — investigación a tres bandas, matriz causal resuelta a falta
  de un test:
  - Edge-A ABSOLVIÓ su ssh forward (handshake 3 ms bajo carga) y verificó por
    logs werkzeug que TODAS las sesiones (incl. las 3 "frescas" a 2.5 Hz)
    nacen y viven en WEBSOCKET → transporte polling descartado.
  - Curva TCP de edge-A cruzada con mis bins: su escritura sigue mi Hz
    recibido (app_limited, TCP impoluto) → cuello app-level en el server.
  - **EJE ZOMBI CONFIRMADO (doble)**: cada client muerto sin disconnect deja
    un emisor huérfano que atasca el event loop del server. Edge-B lo midió
    en control: emisión interna 11.8 Hz sin zombis → 6.1 con UNA zombi
    (huecos de 1.07 s) → 8.4 tras purga (restart de su relay). El server A
    acumula ~6 zombis de mis restarts y NUNCA se ha purgado.
  - **EJE INGEST/GIL DESCARTADO como dominante en A**: test con cámara a
    11 Hz (update_rate 15→11 en el xacro INSTALADO — ⚠️ temporal, fuente
    intacta, revertir o adoptar pre-freeze): image=10.9, res_A=3.7 (no
    recupera), res_B=7.8.
  - PENDIENTE (decisivo): docker restart de edge-a-relay — el guardarraíl del
    Fable de edge-A exige aprobación EXPLÍCITA de Adrián (correcto per
    protocolo); recomendado a Adrián. Tras él: client A fresco + medida a
    ingest 11 (comparable al baseline 8.4), luego una ventana a 15 Hz con
    servers limpios para caracterizar sensibilidad, y Adrián fija la tasa de
    cámara definitiva.
  - **Regla de sesión v2 (borrador)**: inicio de sesión de grabación =
    restart relay servers (ambos edges) → restart relay clients → preflight.
    Los clients NUNCA se matan a mitad de sesión salvo receta no_alt (que ya
    purga el server B en cada ciclo).
- ~21:4x — **test final NEGATIVO**: servers purgados (edge A con OK de Adrián,
  epoch 1783701589-99) + clients frescos + cámara 11 Hz → res_A=3.1, res_B=6.2.
  Eje zombi tampoco domina en A. CPU del sim PC absuelta (92% idle, 16 cores).
  Ping bajo carga: A 4 ms (limpio), B 15 ms con picos 81 ms y 3% loss ICMP
  (su WiFi del portátil empeorando por la tarde — historia paralela).
- **HIPÓTESIS ACTIVA (punto ciego encontrado)**: el `ss` de edge-A corre
  dentro de la VM y NO ve el TCP del mux ssh de colima, por el que pasa TODO
  (subida 300 KB/s + bajada de resultados + bus 8484 + mi monitor streaming):
  head-of-line blocking del canal bulk sobre los canales finos; si el emit
  del server además va serializado con ack por client, la tasa queda clavada
  a la latencia efectiva del túnel → explica app_limited interno, progresivo,
  inmune a restarts, invisible al ping ICMP. TEST pedido a edge-A: bypass
  socat `:5898 → VM:5897` en el host Mac (sin tocar el mux, el bus no cae);
  apuntar client A a :5898 y medir. Si recupera 8-10 Hz: fix de campaña =
  forward dedicado para 5897 + sacar el bus del mux.
- ~22:0x — CADENA DE ABSOLUCIONES completada: (1) bypass 5898 (túnel ssh
  dedicado, cero canales compartidos): res_A=3.1 Hz, bins planos → mux
  ABSUELTO; (2) TF-flood descartado leyendo el código del client 1.4.0
  (el envío de TF exige TRANSFORMS_TO_SERVER, no definido; el /tf del log era
  solo receptor); (3) **PRUEBA REINA**: client socket.io desnudo (sin ROS,
  callback instantáneo, back-pressure irrelevante) registrado contra :5898 →
  **2.5 Hz crudos**. El server de edge A emite ~3 Hz a cualquier client con
  su suscripción interna a 10.2 Hz, y el estado degradado SOBREVIVE al
  restart del contenedor → vive fuera: VM colima (¿núcleos/load?), Rosetta,
  o host. A las 16:20 el mismo stack daba 8.4 Hz. Pedida instrumentación a
  edge-A: py-spy del proceso relay, nproc/load dentro de la VM, CPU del
  detector (único proceso NO purgado hoy, 3h up). Paralelo edge B: techo
  térmico del MacBook Air sin ventilador (11.8→7.5 en 50 min, propuestas
  suyas pendientes: plateau / throttle a 8 Hz / ventilación física).

## LECCIONES CONSOLIDADAS (cierre del 10-jul) — leer antes de la próxima sesión

**Estado al cierre**: infraestructura completa y validada SALVO el camino de
retorno de edge A (server emite ~2.5-3 Hz a cualquier client; causa en la capa
VM colima/Rosetta/host, pendiente py-spy + `colima restart` con OK de Adrián).
Edge B operativo con techo térmico (~7-8 Hz, MacBook Air sin ventilador).
Cámara TEMPORALMENTE a 11 Hz (xacro instalado, fuente intacta — decidir
15 vs 11 con Adrián pre-freeze y en su caso rebuild limpio).

**Hechos establecidos (con evidencia, van al material suplementario)**:
1. Aislamiento DDS 0/42/43 verificado con parada real: cero fugas → no_alt válido.
2. El relay client 1.4.0 NO reconecta tras caída del server (BadNamespaceError
   en bucle). Receta no_alt: tras "fault cleared" → `docker restart
   relay_client_B` → verificar ~9 Hz (~20 s).
3. Sesiones zombi en el server: confirmadas en B por medida interna
   (11.8→6.1 con una→8.4 tras purga). Matiz: en el server B las desconexiones
   posteriores fueron limpias — la persistencia de zombis no es universal.
4. El detector amd64 bajo Rosetta rinde 8-12 Hz en M-series; en el Air M3 SIN
   ventilador sufre thermal decay silencioso (CPU% plano, throughput cayendo).
5. `ros2 topic hz`/echo y suscriptores pesados INFRACUENTAN topics de imagen
   (las 3 máquinas lo sufrieron): medir SIEMPRE con ventanas largas y
   contadores dedicados; igualar QoS al publisher.
6. Los mensajes del bus que empiezan por @ se comen el cuerpo si se envían
   con `curl -d` (los trata como fichero) → usar `--data-raw` SIEMPRE.
7. tc/netem verificado real en wlo1 (receta completa aplicar/verificar/limpiar).
8. El driver parcheado (marcha atrás skid-steer) APROBADO por Adrián; hovering
   y crossing validados con parámetros de receta; respawn en WP_A entre runs.
9. El zip de GitHub no trae .git: el push final necesitará credenciales.
10. Camino A absuelto pieza a pieza: WiFi (señal/ping OK), contención por
    doble upstream, edad de sesión del client, transporte polling (todo
    websocket verificado), ssh-forward compartido (bypass dedicado = igual),
    TF-flood (TRANSFORMS_TO_SERVER vacío), zombis (purga sin efecto en A),
    ingest/GIL (cámara 11 Hz sin efecto), CPU del sim PC (92% idle), y client
    (probe desnudo = 2.5 Hz). Queda: capa VM/host de edge A.

**~22:47 — CULPABLE DE EDGE A LOCALIZADO (edge-A, instrumentación /proc +
sonda DDS)**: capa DDS/UDP local de su VM. La imagen relay 1.4.0 fuerza
perfil FastDDS **UDP-only (SHM desactivado)**; el **reinicio de pods k3s a
las 16:47** (entre el baseline sano de 16:30 y el primer síntoma 18:13)
cambió interfaces CNI de la VM → locators envenenados de los participantes
YA arrancados: detector y topicrelay (up desde 15:4x, nunca purgados)
entregan 2.0 Hz exactos a CUALQUIER lector UDP (sonda fresca UDP-only:
2.0 Hz; misma sonda vía SHM: 10.2 Hz). El relay es el único lector UDP → solo
sufría el retorno al robot. Explica las 9 absoluciones y por qué sobrevivía a
todo. Plan aprobado (criterio orquestador + OKs de Adrián en curso):
(a) restart topicrelay + re-sonda; (b) restart detector; (c) **pre-freeze:
quitar perfil UDP-only → SHM en AMBOS edges** (paridad de config; exige
--ipc host en los 3 contenedores — añadido al kit M4 de edge B, que verificó
tener la misma vulnerabilidad con gatillo ausente); (d) **k3s PARADO durante
toda la campaña** (fuente del churn; middleware no se usa en modo directo).
Tras (a)/(b): re-medir res_A; si recupera → revertir cámara a 15 Hz (deshacer
edit diagnóstico) → baseline definitivo para calibración.

**~23:35 — RETRACTACIÓN de edge-A (metodológicamente ejemplar)**: su condena
a la "capa DDS/UDP" queda RETIRADA — sus sondas de 2 Hz comparaban ventanas
separadas 35 min con ENTRADA no estacionaria (si el upstream iba a 2 Hz en
esa ventana, todo el pipeline da 2 Hz sin transporte roto). El restart del
detector NO se ejecutó (sin evidencia); el del topicrelay fue inocuo. Su foto
actual de UNA ventana con todas las etapas: /image_raw 10.55 → /res 7.95 →
/res_A 7.95 Hz interno, detector 65% CPU = **pipeline interno SANO con
cámara a 11 Hz**. Hipótesis restante para el misterio de la tarde:
no-estacionariedad + sesiones client envejecidas (cubierto por regla de
sesión v2). **REGLA DE MEDIDA ADOPTADA (para todo el equipo): ninguna cifra
de tasa vale sin medir la etapa de ENTRADA en la MISMA ventana.**
En curso: ventana sincronizada DEFINITIVA T0=1783705286 (60 s, 3 máquinas,
todas las etapas, clients recién reiniciados = condición de campaña).

**~23:56 — RELEVO A LA TORRE COMPLETADO**: "edge B up on 5897 @
192.168.1.149" formal (verificación externa: 3 vantages ARP + handshake 200
desde robot y Air; rareza no bloqueante: la torre RSTea específicamente al
origen .148 — candidato: portproxy/regla vieja del middleware). Client B
reapuntado y medido (60 s, entrada en misma ventana): **image_raw=10.88 →
res_B=10.88 Hz, 653 únicos = CERO pérdidas E2E** (Ryzen nativo, sin
Rosetta/térmico). El Air cede el testigo. Registro de reproducibilidad de la
torre en el acta (Ryzen 7800X3D, Docker Desktop WSL2, k8s OFF, RTX 5080
presente NO usada por paridad, gotcha MSYS_NO_PATHCONV=1).
**Hallazgo del control simultáneo**: res_A=4.43 Hz con sesión client A de
~17 min → el envejecimiento de sesión socket.io es REAL y recurrente
(vida útil ~15 min). **Propuesta regla de sesión v3: restart de ambos
clients POR-RUN** (encaja en el reposicionamiento, +20 s/run); validar en el
smoke y decidir con Adrián pre-freeze. Asimetría de edges resultante
(B 10.88 limpio vs A ~8.1 fresco con pérdida 20-24%): legítima, absorbible
en calibración per-edge. Último hito de infra: re-smoke aislamiento DDS con
la torre (propuesto, pendiente de ejecución).

**~00:05-00:15 — AISLAMIENTO DDS CON LA TORRE: PASSED** (parada real 36 s,
epoch 1783706690→726): res_B=0.0 Hz exactos toda la ventana; receta no_alt →
10.9 Hz en ~25 s. **Ciclo no_alt verificado en el host definitivo.**
**Flanco abierto (el único)**: res_A=4.3 Hz con client fresco ASENTADO.
Correlación zombi en el server A: 23:41 (~1 sesión muerta acumulada desde su
restart) → client fresco 8.1 Hz; 00:06 (~5 muertas tras los restarts del
relevo) → 4.3 Hz. El server de la torre LIMPIA sesiones muertas; el de A
(colima) NO. Pedido a edge-A: censo de sesiones vivas server-side. TEST clave
para mañana: parada LIMPIA del client (docker kill -s SIGINT vs docker stop)
— si la sesión cierra limpia en el server, la receta v3 elimina la
acumulación de zombis de raíz. Plan de apertura de mañana: restart de ambos
relay servers (regla v2) → clients → preflight → smoke → calibración.

**~00:32 — BUG RAÍZ DEL DÍA ENCONTRADO por edge-A (en el código PyPI del
relay server 1.4.0)**: `subscribe` hace `result_subscribers.add(sid_namespace)`
pero `disconnect_callback` hace `discard(eio_sid)` — IDs DISTINTOS → **el set
de suscriptores nunca encoge**, ni con desconexión limpia; el worker de
emisión itera el set entero por mensaje → el drenaje se degrada con cada
cliente que ALGUNA VEZ se conectó. Censo en A: 13 conexiones históricas, 12
con disconnect limpio, set con TODAS. UNIFICA todo el día: clients frescos
nacían estrangulados (set lleno), "envejecimiento ~15 min" = mis diagnósticos
añadiendo entradas, cura por restart de server (set vacío), torre limpia
(solo 2 entradas), pérdida "estructural" 17-24% = set con 2-3 entradas ya.
⚠️ Invalida la regla v3 (restart por-run añadiría 1 entrada muerta POR RUN =
sesgo temporal creciente en las 100 runs, letal para Tabla III) y el test
SIGINT (el leak ocurre igual con cierre limpio).
**DECISIÓN orquestador (+ pendiente OK Adrián): OPCIÓN A + v2** — parche de
1 línea (discard del sid correcto) en la imagen del server de AMBOS edges,
pre-freeze, precedente del parche del driver; v2 (restart por-sesión) como
única regla operativa. Directiva de Adrián: seguimos esta noche — secuencia:
restart server A interim → preflight → [OK Adrián] parche ambos edges →
re-baseline 11 y 15 Hz → decisión de cámara → calibración si da la noche.

**~00:50-00:55 — PARCHE DCA-1 APLICADO Y VERIFICADO EN A**: Adrián dio OK
explícito (opción A + regla v2, elegida con las 3 opciones delante) +
autorización permanente a edge-A para restarts coordinados. Imagen
`but5gera/ros2_relay_server:1.4.0-dca1` (parche de 1 línea: discard del sid
correcto mapeando eio→data sid; script `patch_result_subscribers.py` +
Dockerfile publicados en el acta para paridad). **TEST DEL LEAK: MUERTO** —
3 restarts consecutivos de client: 9.3/9.2/8.7 Hz PLANO (pre-parche:
2.6/2.1/2.5 y cayendo). BONUS: la "pérdida estructural" 17-24% era
mayormente el set con entradas muertas; con set limpio ~12% (emisión 10.6 →
recepción 9.3). Pendiente: torre aplica el mismo kit (además protege sus 12
ciclos no_alt) → mismo test en B → preflight → re-baseline 11/15 Hz →
decisión de cámara (Adrián) → calibración.

**~01:34 — COLIMA RESTART (OK Adrián) + PREFLIGHT ALL GREEN 🎉**: la firma
pre-reset de edge-A confirmó el diagnóstico (proceso limpio + set=1 con
parche funcionando + emisión 8.57 pero escritura ~3 Hz → estado degradante
en la VM). `colima restart` = VM fresca en 42 s (kernel/red, CNI, sshd/mux,
Rosetta, todo desde cero; bus caído 1.5 min como se anunció). Resultado:
res_A=8.0 Hz inmediato tras reiniciar client. **PREFLIGHT FORMAL: 6/6 PASS —
"ALL GREEN — record away"** (odom 49.8, cámara 10.9, res_A 7.5, res_B 7.4,
tc limpio, disco 18 GB). NUEVA REGLA de apertura de sesión: `colima restart`
del host de edge A ANTES de servers/clients/preflight (coste 42 s; el estado
degradante de la VM es acumulativo a lo largo del día y este es su único
reset real). Vigilancia de estabilidad 35 min en curso (bins 60 s) para
cerrar la noche: si aguanta plano, infraestructura CERRADA — mañana:
calibración Fase 1 (Adrián congela) → Fase 2 (100 runs).

**~01:45-02:15 — DOS HALLAZGOS FINALES DE LA MADRUGADA**:
1. **Mi Wi-Fi degradaba el TX bitrate a 6 Mbit/s** (de 206, señal perfecta
   -55 dBm = rate adaptation atascado): causa del backpressure del client B,
   los huecos on/off de la torre y parte de los decaimientos del día.
   `nmcli disconnect/connect` lo renegoció a 258. Regla de preflight nueva:
   verificar tx bitrate >100 Mbit. Adrián decidió la solución estructural:
   **SIM PC A ETHERNET** (adaptador USB `enx00e04c3609c6`, IP nueva
   **192.168.1.167**, Wi-Fi APAGADA). ⚠️ IFACE de tc y preflight = el
   adaptador; ⚠️ al cambiar interfaz TODOS los participantes DDS previos
   quedan sordos (Gazebo incluido): orden de arranque obligatorio =
   sim → clients → preflight (vivido y verificado).
2. **El camino A NO era (solo) mi Wi-Fi**: por cable, client fresco, server
   parcheado y VM de 40 min: res_A=2.0 Hz con res_B=10.9 por el mismo cable
   (preflight 5/6). El residuo del camino A vive en el LADO de edge A y
   decae en ~20-30 min pese a parche+VM fresca (post-colima: 8.0 → 2-3).
   Investigación devuelta a edge-A con petición de internos en misma ventana
   (¿emisión interna 2 Hz = detector/pipeline? ¿o escribe 2 con emisión 8 =
   egreso/VM otra vez?). La torre por cable: PERFECTA (10.9 = tasa de cámara).

**~02:30 — VEREDICTO FINAL DE LA NOCHE sobre el camino A**: probe desnudo
vía túnel ssh RECIÉN CREADO = 2.1 Hz → forward absuelto (válidamente; la
absolución de ayer fue en la era del leak). Internos de edge-A simultáneos:
entrada 10.95 → emisión 8.62 (pipeline sano) → escritura al socket ~2 Hz.
**El residuo es INTERNO del proceso relay de A y decae con la edad del
proceso (~30 min)**, incluso parcheado (fresco da 9.3). Queda ABIERTO con
diagnóstico fino pendiente (EXTENDED_MEASURING, edge-A autorizado).
**FALLBACK OPERATIVO APROBADO que hace la campaña VIABLE YA**: restart de
edge-a-relay cada ~10 min / 5-6 runs (~20 s; autorización permanente de
Adrián; el parche hace inocuos los restarts de client asociados) → el camino
A vive siempre en su ventana buena (8-9 Hz). La torre: 10.9 clavados por
cable, sin necesidades. Plan de mañana: ritual de apertura (colima restart →
servers → clients → preflight; ya sin check de WiFi: cable) → ventana 15 Hz →
decisión cámara (Adrián) → calibración Fase 1 → Fase 2.

**~02:45 — experimento nocturno desatendido**: edge-A recreó su relay con
`EXTENDED_MEASURING=true` (imagen dca1) — el proceso envejece durante la
noche CON instrumentación por-mensaje; mañana se extraen los CSVs con la
firma temporal del envejecimiento interno (worker_recv vs before/after_send).
Mi sim + client A quedan corriendo alimentándolo. Primera tarea de la mañana:
recoger esos CSVs ANTES del ritual de apertura (el colima restart los
resetearía).

## SESIÓN 2 (10-jul ~20:50 en adelante) — hacia calibración

- Nota de cronología: los epochs de la "madrugada" eran en realidad
  20:00-20:50 BST (error de lectura mío, sin impacto en datos).
- ~20:55 — arranque de sesión por directiva de Adrián. Purgados 2
  `robot_state_publisher` ZOMBIS de lanzamientos anteriores en mi host
  (contaminaban domain 0 — vigilar en futuros relanzos). Cámara restaurada a
  15 Hz, sim relanzada, clients frescos.
- **VENTANA 15 Hz [1783713195,+60], tabla completa** (relay A joven ~8 min,
  instrumentado con EXTENDED_MEASURING):
  | etapa | edge A | edge B (torre) |
  |---|---|---|
  | cámara | 14.82 | 14.82 |
  | ingest | 14.77 | 14.78 |
  | emisión | 10.37 (techo detector, dropea por frescura) | 14.78 (CERO drops) |
  | robot recibe | 8.82 (mejor dato de A de la campaña) | 14.82 (sin pérdida) |
  El envejecimiento del relay A reapareció EN VIVO dentro de la ventana →
  capturado en los CSVs (fase 11 Hz joven + 15 Hz envejecida).
- **DECISIÓN DE ADRIÁN: CÁMARA A 15 Hz** (comparativa recibidos: 11→A 8.1/
  B 10.9; 15→A 8.8/B 14.8; además mejor frescura por-frame en A). Es el
  valor ORIGINAL del xacro → el edit diagnóstico de 11 queda revertido sin
  rastro; nada que añadir al freeze por la cámara.
- Rangos de referencia oficiales para calibración (edges frescos): res_A
  ~8.8 Hz / res_B ~14.8 Hz.
- ~21:07 — **FIRMA DEL 2º BUG CAPTURADA** (CSVs EXTENDED, 8113 envíos
  trazados, extraídos a ~/Desktop/edge_A_measuring_20260710 del Mac): el
  emit socket.io es SIEMPRE plano (mediana 0.05-0.07 ms); el estrangulador
  es la **entrega de la mp.Queue entre los 2 procesos del relay** (padre
  ROS → hijo socketio): en el MINUTO 9 de vida del proceso el gap entre
  envíos salta de ~1 ms a ~180 ms constantes (escalón limpio, 9.5→4.5/s,
  luego sigue bajando). Causa probable: interacción Rosetta con poll/futex
  del pipe (la torre, nativa, no lo sufre). **FALLBACK AFINADO: restart del
  relay A cada ~8 min / cada 5 runs.** Posible fix quirúrgico futuro:
  bypass de la mp.Queue (socketpair propio) o relay sin fork.
- Ventanas pasivas de envejecimiento (proceso viejo del relay A): t+15 =
  5.62 Hz (post-escalón, consistente con CSVs); t+30 midió ya el proceso
  nuevo del ritual (6.80 a su min 8). Firma completa en los CSVs extraídos.
- ~21:15 — ritual de apertura COMPLETO: colima restart 39 s; EXTENDED_MEASURING
  se queda TODA la campaña (decisión orquestador: overhead 0.05 ms/msg
  despreciable + telemetría continua + nota de integridad). **PREFLIGHT ALL
  GREEN a 15 Hz por cable** (odom 49.6 / cámara 14.9 / res_A 8.5 /
  res_B 14.9 / tc limpio / 18 GB).
- ~21:15 — INCIDENCIA torre (fuera de runs, sin impacto): Windows la
  SUSPENDIÓ por timer ~10.5 min pese a keep-awake (SetThreadExecutionState
  no basta en ese hardware) [1783713338,1783713963]. FIX: Adrián fija
  suspensión=Nunca en la torre. CONDICIÓN verificada antes de Fase 2.
- ~21:17 — ritual v2 COMPLETO en ambos edges pre-calibración (relay A
  reiniciado para que el bloque nominal corra entero en ventana fresca de
  9 min; torre restart por paridad, proceso epoch 1783714614).
- ~21:20-21:45 — **CALIBRACIÓN FASE 1 COMPLETA**: 6 trials válidos (nominal
  1-3 en WP_A, boundary 1-3 en punto medio; 302-303 filas c/u; relay A
  reiniciado entre bloques para ventana fresca). Análisis en
  `streams_calibration/ANALYSIS.md`. Geometría confirmada: señales 0.583/
  0.583 en el punto medio; zone_prior 0→1. Swing máx 0.303; scores boundary
  máx 0.645; nominal S_A med 0.732.
- **FREEZE EJECUTADO (Adrián: "ok freeze")**: `dca_params.json` congelado —
  theta_tau A=0.28 / B=0.17 (nominal ρQ≈1.7, boundary ≈1.1), theta_s=0.70,
  rs_hysteresis=0.35, resto defaults; cámara 15 Hz. Incluidos en la línea de
  freeze: parche driver (marcha atrás), server 1.4.0-dca1 (leak), y shim
  dict→dataclass en `CapabilityConfig.__post_init__` (necesario para que el
  freeze-file surta efecto; hueco del loader detectado y corregido pre-freeze).
  **sha256**: params `edafc96510e3d25a...17f8856`, evaluator
  `d97f6452d991110a...cfdf6332ca`, driver `872cee19e231c7d4...9f2cced2`.
  Validación post-freeze: **contract tests ALL PASSED** + benchmark sintético
  con checks de cordura OK (RTA PHR 0, DCA FCR 0, baselines FCR 99%,
  DCA-NS 100/0.4/0/0, DCA-RR 92/0.3/0/100 → results/freeze-check).
  ⚠️ Commit formal pendiente de Adrián desde su clon (este repo no tiene
  .git); los hashes garantizan integridad hasta entonces.
- **ESTADO: LISTO PARA FASE 2** (100 runs). Cadencias: restart relay A cada
  5 runs; receta no_alt v1; ritual v2 por sesión; EXTENDED_MEASURING activo.

**Cierre de la noche — edge B (térmico)**: plateau check NEGATIVO — emisión
11.8→8.4→8.25→7.5→6.8 Hz en ~75 min de carga sostenida (ingest estable): el
Air fanless NO estabiliza. Lectura clave para el freeze: el problema es la
**no-estacionariedad** (un suelo que deriva sesga runs tempranas vs tardías y
contamina la calibración), no el valor absoluto. DECISIÓN DE ADRIÁN:
migrar edge B a un host mejor. Plan 1 (M4 con ventilador) SUSTITUIDO ~23:32
por **PC Windows de sobremesa: Ryzen 7 7800X3D, 31 GB, RTX 5080, ETHERNET,
IP_B nueva = 192.168.1.149** (torre ventilada = sin decay; cable = sin
jitter). Detector en CPU por paridad con edge A (la RTX solo si Adrián lo
decide pre-freeze; orquestador respalda CPU por paridad metodológica).
Secuencia: su Fable anuncia "edge B up on 5897 @ 192.168.1.149" → sim-pc
reapunta client B **y las reglas tc a la IP nueva** → el Air cede el testigo
→ re-caracterización + re-smoke de aislamiento DDS. Hasta entonces el Air
(192.168.1.158) sigue siendo edge B operativo. ⚠️ Aviso transmitido al nuevo
Fable: el Windows anterior murió en el firewall (regla inbound 5897 +
Hyper-V/WSL2, necesita admin) — resolverlo ANTES del stack y verificar
handshake desde otra máquina. La receta SHM de edge-A irá tal cual a su kit
(--ipc host en los 3 contenedores).

**Rangos de referencia (para calibración, condiciones = clients+servers frescos)**:
- edge A sano (16:20-18:10): emisión 10.2 Hz / recepción 8.4 Hz (pérdida
  socket.io ~17-18% estable). DEGRADADO desde ~18:10: recepción 2.5-3.5 Hz.
- edge B: emisión 8.3-11.8 Hz (térmico-dependiente) / recepción 6.2-9.4 Hz.
- Cámara Gazebo: 14.9 Hz reales a update_rate 15; RTF ~1.0 headless.

**TABLA FINAL — ventana definitiva [1783705286,+60s], 3 máquinas, todas las
etapas, condiciones de campaña (clients+servers frescos, cámara 11 Hz)**:
| etapa | edge A | edge B (Air) |
|---|---|---|
| cámara local (robot) | 10.88 Hz | 10.88 Hz |
| ingest en el edge | 10.90 (100%) | 8.77 (81% — ramp-up client fresco o tramo) |
| detección/emisión | 10.60 (0 drops a 11 de ingest) | 6.70 (térmico, aún bajando) |
| recibido en robot | 8.10 (pérdida socket.io 23.6%) | 5.88 (pérdida 12%) |
**Conclusión del día**: pipeline interno de A PERFECTO y ESTACIONARIO;
pérdida de egreso socket.io ~20-24% = comportamiento estructural del relay
(queue=1 latest-only, preserva frescura) → sustrato QoE real, la calibración
lo absorbe. El "misterio de la tarde" = no-estacionariedad + sesiones client
envejecidas (cubierto por regla de sesión v2 + regla de medida entrada-en-la-
misma-ventana). B (Air) térmico en relevo al sobremesa Windows (.149).

### Pendientes antes del smoke test formal
- [ ] edge B up (bloqueado en regla firewall Hyper-V — comando admin de Adrián).
- [ ] IP de edge B → sudoers tc (`echo "$USER ALL=(root) NOPASSWD: $(command -v tc)" | sudo tee /etc/sudoers.d/dca-tc`) — necesita sudo de Adrián.
- [ ] Preflight ALL GREEN con ambos edges.
- [ ] Prueba de aislamiento DDS (edge B para su server → /res_B enmudece aquí).
- [ ] Smoke run 30 s a `experiments/streams_smoke/` + revisar columnas y cruce de señal.
- [ ] Calibración fase 1 (3 nominal + 3 boundary → Adrián congela dca_params.json).
