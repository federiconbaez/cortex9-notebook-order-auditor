# cortex9-notebook-order-auditor (`nbaudit`)

Detecta notebooks de Jupyter que **solo funcionan en cierto orden o con estado oculto**, y da el **orden mínimo
que lo reproduce** y el que lo hace funcionar, verificados re-ejecutando en kernels nuevos.

## El problema
El notebook anda en la máquina de quien lo escribió porque corrió la celda 7 antes que la 3, corrió dos veces la
que hace `append`, o borró la celda que definía `datos`. En otra máquina, *Restart & Run All* falla, o corre y da
números distintos a los guardados. Un linter ve algunos nombres sin definir; no ve salidas rancias, celdas no
idempotentes ni dependencias por archivos, y no dice qué orden produjo lo que está guardado.

## Cómo funciona
1. **Dataflow sobre el AST** por celda: nombres que lee antes de definir, que define, que borra (`del`) y que
   modifica en el lugar (`append`, `update`, `x[k] =`, `x.attr =`, `+=`), respetando alcances de funciones,
   lambdas, clases y comprensiones.
2. **Re-ejecución hermética:** cada ejecución es un intérprete nuevo, en un directorio temporal vacío (o una
   copia de `--datos`), con `PYTHONHASHSEED=0`. De arriba hacia abajo se corre dos veces: lo que cambia entre
   esas dos corridas (azar, hora) es no determinista y no se compara.
3. **Síntoma:** la primera celda que falla, o la primera cuya salida no coincide con la guardada.
4. **Permutaciones mínimas:** candidatos que difieren del orden de arriba hacia abajo en una celda (insertar una
   celda posterior antes de quien la lee, mover una anterior después, repetir una). El dataflow los ordena y
   explica; después va el orden registrado por los contadores de ejecución y al final el resto a ciegas.
5. **ddmin** reduce el orden que falla y el que funciona a las celdas necesarias; los dos se confirman en
   kernels nuevos.

| tipo | qué significa |
|---|---|
| `falla-en-orden` | de arriba hacia abajo falla; otro orden de las mismas celdas funciona |
| `estado-oculto` | falla y ningún orden lo arregla (por ejemplo, se borró la celda que definía algo) |
| `salida-rancia` | corre, pero la salida guardada vino de otro orden |
| `no-idempotente` | la salida guardada vino de correr una celda más de una vez |
| `irreproducible` | ningún orden probado reproduce la salida guardada |

Arquitectura hexagonal: `domain/` (dataflow, candidatos, ddmin, modelo; sin E/S, verificado en CI),
`ports.py` (`NotebookSource`, `Kernel`, `Report`), `adapters/` (`.ipynb` sin nbformat, kernel en subproceso,
reportes), `app.py`, `cli.py`.

## Instalación y uso
```
pipx install git+https://github.com/federiconbaez/cortex9-notebook-order-auditor
nbaudit check analisis.ipynb --python .venv/bin/python --datos ./datos
nbaudit check notebooks/*.ipynb --json
```
`--python` es el intérprete con las dependencias del notebook. Códigos de salida: 0 sin problemas, 1 algún
notebook depende del orden o de estado oculto, 2 error. **nbaudit ejecuta el código del notebook:** usalo con
notebooks en los que confiás.

Salida real:
```
examples/notebooks/04_parametro_cambiado.ipynb: 1 problema (12 ejecuciones)
  SALIDA-RANCIA   celda 3 `print(f"final: {final:.2f}")`: la salida guardada 'final: 121.00' no sale de arriba hacia abajo, que da 'final: 110.00'
    falla:     celdas 1 → 2 → 3
    funciona:  celdas 1 → 4 → 2 → 3
    por qué:   la celda 4 cambia `tasa`
```

## Resultados medidos
20 notebooks de ejemplo (`examples/build.py`) generados ejecutando el orden del "autor" con el mismo kernel y
guardando contador y salida de la última ejecución de cada celda, como Jupyter:

| notebook | tipo | celda | orden que funciona | ejecuciones |
|---|---|---|---|---|
| 01 usa antes de definir | falla-en-orden | 3 | 2 → 4 → 3 | 7 |
| 02 celda borrada | estado-oculto | 2 | — | 5 |
| 03 import tarde | falla-en-orden | 2 | 1 → 3 → 2 | 7 |
| 04 parámetro cambiado | salida-rancia | 3 | 1 → 4 → 2 → 3 | 12 |
| 05 `append` dos veces | no-idempotente | 3 | 1 → 2 → 2 → 3 | 9 |
| 06 `+=` dos veces | no-idempotente | 3 | 1 → 2 → 2 → 3 | 9 |
| 07 función definida después | falla-en-orden | 2 | 1 → 3 → 2 | 7 |
| 08 función redefinida | salida-rancia | 2 | 3 → 2 | 8 |
| 09 dict mutado después | salida-rancia | 2 | 1 → 3 → 2 | 8 |
| 10 `del` antes de usar | falla-en-orden | 3 | 1 → 3 | 5 |
| 11 global en función | falla-en-orden | 2 | 1 → 3 → 2 | 7 |
| 12 archivo escrito después | falla-en-orden | 2 | 1 → 3 → 2 | 7 |

**12 de 12 detectados con el tipo y la celda esperados**, cada orden verificado aparte re-ejecutándolo, y **0
falsos positivos en los 8 limpios** (uno con `random` sin semilla, uno con `+=` corrido una vez, función
redefinida en orden, archivo escrito antes de leerse, clases y excepciones, `repr` con direcciones de memoria,
magias de IPython y una celda sin ejecutar).

**Lo que aporta el dataflow, medido.** En estos notebooks chicos casi no cambia la cantidad de ejecuciones (107
con guía contra 109 sin guía): con 3 o 4 celdas, probar a ciegas cuesta lo mismo. Lo que sí da en todos los
casos es la explicación (`por qué`). En un notebook de 60 celdas donde la celda 6 usa un nombre que define la
59: 19 ejecuciones con guía contra 25 sin guía, y **sin contadores de ejecución guardados, 19 contra 71**.

`make demo` reproduce todo; la aceptación corre en CI en Python 3.11 y 3.13.

## Límites honestos
- Reporta un problema por notebook, el primero de arriba hacia abajo: después de una celda rota, lo que sigue
  no se puede juzgar. Arreglado ese, se vuelve a correr.
- El kernel no es IPython: ejecuta Python puro, muestra la última expresión con `repr`, saca las líneas mágicas
  (`%time x` deja `x`) y no tiene `display()` ni salidas ricas; solo compara stdout y `text/plain`.
- Las dependencias por archivos, variables de entorno o red no las ve el AST: se encuentran por el orden
  registrado o probando a ciegas, sin explicación de dataflow (el notebook 12).
- Los candidatos cambian una sola celda de lugar; un defecto que necesita dos movimientos a la vez queda como
  `estado-oculto` o `irreproducible` si el orden registrado tampoco lo arregla.
- Una celda que excede `--timeout` se reporta como `estado-oculto` con el motivo `Timeout`: nbaudit no
  distingue un bucle infinito de una celda lenta; subí `--timeout` si la celda es legítimamente larga.
- Los 20 notebooks de aceptación son sintéticos, escritos para cubrir mecanismos distintos; no son una muestra de
  notebooks reales.
