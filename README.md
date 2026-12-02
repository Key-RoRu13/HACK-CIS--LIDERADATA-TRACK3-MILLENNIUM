# RADAR IA · cobranza preventiva

Solución del reto Fintech de Millennium: ordenar contratos por riesgo de
alcanzar **7 o más días de atraso** en las próximas dos semanas y priorizar
la gestión de cuotas próximas a vencer.

## Entregables

| Archivo | Contenido |
|---|---|
| [`predicciones/predicciones_contrato.csv`](predicciones/predicciones_contrato.csv) | **492 contratos**, corte 01/11/2026. Solo utiliza información conocida hasta ese corte. |
| [`predicciones/predicciones_cuota.csv`](predicciones/predicciones_cuota.csv) | **702 cuotas** de 351 contratos, con vencimientos entre el 02/11 y el 15/11. Cada cuota recibe un puntaje propio. |
| [`index.html`](index.html) | Presentación interactiva de la priorización y una gestión preventiva. Los identificadores y perfiles mostrados son **ficticios**; solo se conserva la distribución de los puntajes del primer entregable. |

Los dos CSV de entrega siguen exactamente los encabezados, las filas, los
identificadores y el orden de las plantillas oficiales. **No se publican**
el Excel, registros GPS, bases de entrenamiento, claves ni valores
financieros individuales.

## Modelo y validación

[`generar_predicciones.py`](generar_predicciones.py) reconstruye variables
de pagos **a cada fecha de corte** a partir del Excel original, escribe dos
CSV de entrenamiento privados, los vuelve a leer, ajusta dos regresiones
logísticas y genera/verifica ambos entregables. Un pago o una cuota completada
después del corte no se emplea como predictor.

Para contrato, la etiqueta histórica identifica al menos una cuota con
atraso de 7 días entre las que vencen en los siguientes 14 días. Para cuota,
los ejemplos históricos se etiquetan si fueron completados con 7 o más
días de atraso o ya habían cumplido 7 días sin completarse. Las cuotas
«Refinanciada» no se etiquetan como impagas. Se respeta la exclusión de
clientes ya en mora para simular el segundo entregable.

| Validación interna | Evaluación temporal | Recall@20 % |
|---|---|---:|
| Contrato | Corte 11/10; 497 filas | **60,5 %** |
| Cuota | Cuotas 12–25/10; 747 filas | **72,7 %** |

Son **resultados históricos internos**, no el puntaje oculto del concurso
ni probabilidades calibradas externamente. Las señales recientes del modelo
de cuotas se eligieron tras compararlas en tres cortes históricos; esas
métricas no son una prueba externa independiente.

**GPS no interviene en los puntajes.** Los agregados recibidos se repetían
en cortes diferentes: incluirlos habría mezclado observaciones futuras con
historia. Falta de señal tampoco se interpreta como inactividad.
[`descargar_gps_semana.py`](descargar_gps_semana.py) permite consultar **solo
el 2–8 de noviembre**, opcionalmente y de forma local, sin escribir el token
en archivos; descargar no implica una mejora predictiva demostrada.

## Reproducción autorizada

Se necesita Python 3.10+ y los archivos oficiales del reto **solo en un
equipo autorizado**, dentro de `insumos_privados/`:

```text
insumos_privados/
  millennium-cuotas-y-pagos-1nov.xlsx
  plantilla_predicciones.csv
  plantilla_predicciones_cuota.csv
```

Desde la raíz de este repositorio:

```bash
python generar_predicciones.py
```

No requiere paquetes de Python adicionales. Regenera los CSV de
entrenamiento **dentro de `insumos_privados/`**, que está excluido de Git,
y deja los dos entregables en `predicciones/`.

La interfaz se puede abrir localmente con `index.html`; necesita Internet
para cargar sus bibliotecas visuales desde CDN. Es una **demo sintética**,
no un sistema de cobranza conectado a datos privados en producción.
Ver [`DEMO.md`](DEMO.md) para un guion breve.

## Uso responsable

El Top 20 % orienta una revisión humana, no una sanción automática. Una
señal asociada al riesgo no demuestra su causa. Los datos originales
permanecen fuera del repositorio y deben eliminarse según las reglas del
evento.
