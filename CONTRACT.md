# CONTRATO — cortex9-notebook-order-auditor (`nbaudit`)

## Dolor
Un notebook "funciona" en la máquina de quien lo escribió porque las celdas se corrieron en otro orden, alguna se
corrió dos veces o se borró una celda que definía algo. Al hacer *Restart & Run All* en otra máquina falla, o
peor: corre y da números distintos a los guardados. Nadie sabe qué orden produjo esas salidas.

## Mecanismo
1. **Dataflow sobre el AST:** por celda, nombres que lee antes de definirlos, que define, que borra (`del`) y que
   modifica en el lugar (`append`, `update`, `x[k] =`, `x.attr =`, `+=`), con alcances de funciones, lambdas,
   clases y comprensiones.
2. **Re-ejecución hermética:** cada ejecución es un intérprete nuevo en un directorio temporal vacío, con
   `PYTHONHASHSEED` fijo. Se corre de arriba hacia abajo dos veces; las salidas que cambian entre esas dos
   corridas son no deterministas y no se comparan.
3. **Síntoma:** la primera celda que falla, o la primera cuya salida no coincide con la guardada.
4. **Permutaciones mínimas:** candidatos que difieren del orden de arriba hacia abajo en una sola celda
   (insertar una celda posterior antes de quien la lee, mover una anterior después, repetir una celda). El
   dataflow los ordena; después va el orden que registran los contadores de ejecución y al final el resto a
   ciegas (para dependencias que el AST no ve, como archivos).
5. **Minimización y confirmación:** ddmin reduce el orden que falla y el que funciona a las celdas necesarias;
   los dos se vuelven a correr en kernels nuevos.

Tipos: `falla-en-orden`, `estado-oculto` (ningún orden de las celdas que quedan lo arregla), `salida-rancia`,
`no-idempotente` (la salida guardada sale de repetir una celda) e `irreproducible`.

## Puertos
- `NotebookSource`: leer celdas de código, contadores y salidas guardadas (`.ipynb`).
- `Kernel`: ejecutar una lista de celdas en un orden, en un proceso nuevo.
- `Report`: texto y JSON.

## CLI
```
nbaudit check NB.ipynb... [--python PY] [--datos DIR] [--timeout S] [--max-runs N] [--sin-guia] [--json]
```
Códigos: 0 sin problemas; 1 algún notebook depende del orden o de estado oculto; 2 error.

## Aceptación
20 notebooks de ejemplo generados ejecutando el orden del "autor" como lo registraría Jupyter: **12 defectuosos
con mecanismos distintos detectados 12 de 12**, cada uno con el tipo y la celda esperados y con un orden
reproductor que se verifica aparte re-ejecutándolo; **0 hallazgos en los 8 limpios** (incluidos uno no
determinista, uno con `+=` corrido una sola vez, magias y celdas sin ejecutar).
