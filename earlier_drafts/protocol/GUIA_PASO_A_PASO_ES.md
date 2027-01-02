# Guía paso a paso — obtener los datos reales de la Tabla III

Guía "para tontos", en orden, de principio a fin. Cada paso dice qué hacer,
quién lo hace y qué tienes que ver para saber que ha salido bien. Los
detalles técnicos completos están en `TESTING_PROTOCOL.md` y en los ficheros
`AGENT_*.md` — esta guía es tu checklist de campaña.

## 0. Qué vas a montar (foto general)

- **PC de simulación** (laptop Linux, Ubuntu 20.04): corre Gazebo con el
  Summit XL en la casa turtlebot3, dos "relay clients" que mandan la cámara
  a los dos edges, el driver que mueve al robot y el recorder que escribe
  los CSV. También inyecta los fallos de red (tc).
- **PC middleware A** (la máquina Linux fija): el "edge A" — relay server +
  detector de objetos. Debe estar sano TODA la campaña. No se toca.
- **PC middleware B** (el Surface): el "edge B" — igual que A, pero es el
  edge que se manipula (pararlo en los runs no_alt). Por eso el Surface va
  aquí: su única tarea extra es parar/arrancar un contenedor.
- La señal radio es un modelo de dos antenas virtuales sobre la posición del
  robot en el mundo simulado; la latencia/pérdidas/frescura son REALES
  (llegada de los resultados por tu red). Las máquinas NO se mueven de sitio
  durante los runs.

## 1. Antes de empezar (30 min)

- [ ] Los 3 PCs encendidos, en la misma red, con buena conexión.
- [ ] Apunta las IPs en esta tabla (las usarás en todos los comandos):

| Máquina | Rol | IP |
|---|---|---|
| Laptop sim (Linux) | robot + fallos | ______________ |
| PC fijo Linux | edge A | IP_A = ______________ |
| Surface | edge B | IP_B = ______________ |

- [ ] Pasa a cada Fable su fichero: `AGENT_MIDDLEWARE_PC_A.md` al del PC A,
  `AGENT_MIDDLEWARE_PC_B.md` al del Surface, `AGENT_SIM_PC.md` al del
  laptop. Y a los tres, `TESTING_PROTOCOL.md`.
- [ ] Dile a cada Fable la IP de las otras máquinas y su `ROS_DOMAIN_ID`:
  sim = 0, PC A = 42, Surface = 43. (Esto evita que los PCs "se vean" por
  DDS y se salten el relay — rompería el experimento.)

## 2. Levantar los dos edges (Fables de A y B; ~30-60 min)

- [ ] Fable de PC A: sigue su fichero (relay server en puerto 5897 +
  detector + remap `/res → /res_A`). **Hecho cuando te diga**: "edge A up
  on 5897" y su IP.
- [ ] Fable del Surface: igual con `/res_B`. En Windows seguirá su sección
  "If this PC is the Windows Surface" (WSL2 con red espejada, o Docker
  Desktop con `-p 5897:5897`). **Hecho cuando**: "edge B up on 5897".
- Si algo no arranca, es problema de ese PC — su Fable lo pelea; tú solo
  necesitas el "up" de los dos.

## 3. Preparar el PC de simulación (Fable del sim; ~30 min)

- [ ] Compilar y lanzar el sim headless (su fichero, secc. 1):
  `ros2 launch summit_xl_foxy_sim summit_xl_house.launch.py gui:=false rviz:=false`
- [ ] Clonar este repo y comprobar: `python3 tests/test_contract.py` debe
  acabar en `ALL CONTRACT TESTS PASSED`.
- [ ] Ensayo sin Gazebo (~4 min): `bash ros2_bridge/rehearsal.sh` debe
  acabar en `REHEARSAL PASSED` — prueba TODOS los scripts de la campaña
  con un robot falso; si pasa, cualquier fallo posterior es del entorno
  (Gazebo/relays/red), no del código.
- [ ] Elegir los dos waypoints WP_A y WP_B (pasillo largo de la casa, 10-13 m
  libres) con teleop, y exportarlos (secc. 3 de su fichero).
- [ ] Arrancar los DOS relay clients (docker, secc. 4), uno hacia IP_A y otro
  hacia IP_B. **Hecho cuando**: `ros2 topic hz /res_A` y `/res_B` dan ~10 Hz.

## 4. Smoke test (10 min) — NO te lo saltes

- [ ] Preflight primero (y al inicio de CADA sesión):
  `python3 ros2_bridge/dca_preflight.py --iface $IFACE` en el sim PC debe
  dar ALL GREEN (rates de /odom, /image_raw, /res_A, /res_B; sin reglas tc
  olvidadas; disco).
- [ ] Un run corto de prueba: reposicionar (`--mode goto`), luego RECORDER
  primero (esperar a que logee `recording started`) y ENTONCES el driver
  crossing, 30 s, guardando en `experiments/streams_smoke/`.
- [ ] Cronometra el cruce completo: si Gazebo va lento (RTF<1), el cruce
  puede tardar más de lo esperado — los runs reales graban 75 s para
  cubrirlo; verifica que al final del smoke la señal de A ya está por
  debajo de 0,10.
- [ ] Abrir el CSV: deben existir las columnas
  `C_edge_A_signal ... C_edge_B_available` y moverse con sentido (señal de A
  alta al principio y bajando, `/res` con latencia baja ~0).
- [ ] Prueba de aislamiento: que el Surface pare su relay server → `/res_B`
  en el sim debe quedarse en silencio en segundos → que lo rearranque.
  Si `/res_B` sigue llegando, los dominios DDS están mal puestos: STOP y
  arreglar antes de seguir.

## 5. Calibración (Fase 1; ~1 h) — congela los números ANTES de los runs

- [ ] 3 trials nominales: robot parado en cobertura de A, 60 s cada uno,
  grabando a `experiments/streams_calibration/` (¡NUNCA a streams_real!).
- [ ] 3 trials de frontera: robot parado en el punto medio, 60 s cada uno.
- [ ] El Fable del sim te reporta los rangos de cada columna. Con eso
  rellenas `experiments/config/dca_params.json`:
  - `theta_*` (por capability): que en nominal la reserva quede cómoda
    (rhoQ ≈ 1.3-2.0) y en frontera quede marginal (~1).
  - `arbitrator.rs_hysteresis` (delta_RS): POR ENCIMA del swing de tensión
    observado en frontera (max |tau_A - tau_B|).
  - `arbitrator.theta_s`: por encima del rango de scores de frontera.
- [ ] (Recomendado, 30 min) Caminatas de caracterización: llévate el Surface
  a 2-3 zonas de mala WiFi de tu casa, 60 s midiendo `/res_B` en cada una,
  y usa esos delay/jitter/loss como números de netem (en vez de los 250ms/15%
  por defecto). Luego el Surface VUELVE a su sitio y no se mueve más.
- [ ] Congelar: `git add experiments/config/dca_params.json && git commit -m
  "Phase 1 calibration frozen" && git push`. A partir de aquí, NADIE toca
  código ni config hasta acabar los 100 runs.

## 6. (Opcional, 45 min) Mapa semántico de señal para el zone_prior

Con tu signal mapper (IROS'23): pasear el robot por las dos zonas con el
modelo de dos antenas publicando colores, `/save_pointcloud`, copiar
`pointcloud_data.txt` al sim PC y añadir `--semantic-map pointcloud_data.txt`
al recorder en TODOS los runs. Si no, el recorder usa el prior analítico y
vale igual. (El mapa además es figura para el paper.)

## 7. Los 100 runs (Fase 2; 2-3 sesiones)

Plan (marca casillas; el ORDEN da igual, pero apúntalo):

| Escenario | Modo | Runs | Quién hace el fallo |
|---|---|---|---|
| crossing | clean | 30 | nadie |
| crossing | no_alt | 12 | Surface: para su relay server todo el run |
| crossing | degraded | 8 | Sim PC: tc netem hacia IP_B (comandos en su secc. 5c) |
| hovering | clean | 40 | nadie |
| hovering | jitter | 10 | Sim PC: tc netem delay 120ms±80ms hacia IP_B |

El bucle de cada run de crossing (el Fable del sim lo ejecuta):
1. `--mode goto` para reposicionar en WP_A (SIN recorder — si grabas el
   reposicionamiento, el run queda invalidado).
2. Si toca fallo: aplicarlo AHORA (avisar: "run N starting, mode X").
3. RECORDER primero (75 s) y esperar a que logee `recording started`;
   ENTONCES driver crossing. El orden importa: el recorder tiene un
   warm-up (espera el primer resultado de cada edge, hasta 8 s en los
   no_alt) y si el robot ya está cruzando se pierden esos segundos.
   CSV a `experiments/streams_real/crossing_NNN_<modo>.csv` (el modo EN el
   nombre — el benchmark imprime el recuento por modo y canta los errores).
4. Quitar el fallo, verificar `/res_B` a ~10 Hz de nuevo.

Hovering: aquí es AL REVÉS — driver hovering primero (dura 60 s para darte
margen); cuando logee "at boundary midpoint — hovering", arrancar el
recorder con `--hover-window 10 20 --duration 40`.

Reglas de oro:
- Un run es INVÁLIDO si un relay client murió, el driver saltó por stall o
  el recorder salió antes de tiempo → borrar el CSV y repetirlo. Nunca
  "arreglar" un CSV a mano.
- Nunca dejar un tc activo entre runs (`sudo tc qdisc show` limpio).
- Nada de editar código/config a mitad de campaña.
- Anota en una nota de laboratorio cualquier cosa rara (reinicios, cortes).

## 8. Generar la Tabla III (5 min)

En el sim PC (o donde tengas el repo con los streams):

```bash
python3 experiments/run_benchmark.py --streams experiments/streams_real --tag real
```

Sale en `experiments/results/real/`:
- `table_iii.tex` → pegar en el paper (formato de 3 columnas actual).
- `table_iii_scr.tex` → la variante con la columna SCR (recomendada;
  coméntala con Renxi).
- `results.csv`, `trials.csv` y los logs replayables de gobernanza.

Chequeos de cordura antes de dar nada por bueno:
- El benchmark imprime el recuento de streams por modo — debe cuadrar con
  el plan (30/12/8 y 40/10) — y avisa de crossings sin violación dura
  (t_hard=None): esos runs son inválidos (grabación corta o RTF), repítelos.
- Runtime assurance con PHR ≈ 0 (es reactivo por construcción).
- FCR de DCA-RR = 0.
- Si DCA tiene PHR < ~90%, mirar los fallos en `trials.csv`: spikes del
  mismo tick son pérdidas honestas; fallos sistemáticos = calibración mal
  hecha → STOP, recalibrar, y repetir los runs afectados.

## 9. Entregar

```bash
git add experiments/streams_real experiments/streams_calibration \
        experiments/results/real experiments/config/dca_params.json
git commit -m "Real boundary-region campaign: streams + Table III"
git push
```

Y me pasas: la tabla impresa, los runs inválidos/repetidos y la nota de
laboratorio. Con eso actualizo el paper y los informes.

## 10. Si algo va mal (síntoma → acción)

| Síntoma | Acción |
|---|---|
| `/res_X` no llega | ¿relay server up? ¿puerto 5897? ¿compression "jpeg" IGUAL en ambos lados? ¿firewall del Surface? |
| `/res_B` llega con el server B parado | dominios DDS mal: revisar ROS_DOMAIN_ID 0/42/43 en TODOS los terminales y contenedores |
| El robot se atasca / driver aborta por stall | respawn (comando en AGENT_SIM_PC, "Facts") y repetir el run |
| El recorder no escribe nada | ¿hay pose en `/odom`? ¿llegó al menos 1 resultado por edge (warm-up)? |
| loss ≈ 1 al inicio del CSV | no debería (warm-up corregido); si pasa, revisar rate real de `/res_X` vs `--expected-rate` |
| tc "RTNETLINK answers: File exists" | queda un qdisc antiguo: `sudo tc qdisc del dev $IFACE root` y reintentar |
| Números de DCA absurdos en el benchmark | ¿se congeló dca_params.json ANTES de los runs? ¿algún run grabado con calibración vieja? |

## Extra opcional (avanzado): netem acoplado a posición

`ros2_bridge/dca_netem_coupler.py` hace que latencia/pérdidas reales
dependan de la posición virtual del robot (sombreado tc continuo por edge
según la distancia a cada antena). Si lo usas: en TODOS los runs (los 100,
por comparabilidad), arrancado antes del driver, con los techos calibrados
en las caminatas del paso 5. Detalles: Apéndice C del protocolo.
