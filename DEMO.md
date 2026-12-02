# Guion breve · 75–90 segundos

Abrir [`index.html`](index.html) con Internet. El panel conserva el diseño
del prototipo de cobranza, pero **no contiene códigos de clientes ni valores
financieros individuales**. No grabar el Excel ni los prototipos originales.

1. **Problema (15 s).** «Priorizamos contratos que podrían llegar a siete
   días de atraso y distinguimos las cuotas próximas para actuar a tiempo».
2. **Entrega (20 s).** «Generamos 492 predicciones por contrato y 702 por
   cuota, respetando el corte del 1 de noviembre y los vencimientos».
3. **Interacción (25 s).** Pulsar **Top 20 % priorizado** y luego **Ver guía
   de cobranza**. «Los casos visibles son ficticios; la lista ilustra cómo
   revisar una alerta y proponer un contacto preventivo».
4. **Resultados y límite (20 s).** «En validación temporal interna,
   Recall@20 % fue 60,5 % por contrato y 72,7 % por cuota. No son
   resultados oficiales. Excluimos GPS del puntaje porque no pudimos
   verificar sus cortes históricos».

La gestión siempre requiere revisión humana. Los archivos oficiales están
en `predicciones/`; el panel no reemplaza esos CSV.
