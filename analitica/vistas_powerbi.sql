-- Vistas para conectar Power BI directamente a MySQL (Obtener datos → MySQL).
-- Ejecutar en DBeaver sobre la base lacteos_upec después de migrate.

CREATE OR REPLACE VIEW vw_lotes AS
SELECT l.codigo AS lote, p.codigo AS producto, p.tipo, DATE(l.fecha_elaboracion) AS fecha,
       l.cantidad_producida, l.unidades_merma_proceso, l.estado, l.vencimiento_nominal,
       l.vida_restante_dias, l.vencimiento_dinamico, l.horas_equivalentes, l.metodo_vida,
       (SELECT COALESCE(SUM(c.litros),0) FROM lacteos_consumoleche c WHERE c.lote_id = l.id) AS litros_leche
FROM lacteos_lote l JOIN lacteos_producto p ON p.id = l.producto_id;

CREATE OR REPLACE VIEW vw_kardex AS
SELECT mv.fecha, DATE(mv.fecha) AS dia, l.codigo AS lote, p.codigo AS producto, mv.tipo, mv.cantidad, mv.referencia
FROM lacteos_movimientoinventario mv JOIN lacteos_lote l ON l.id = mv.lote_id JOIN lacteos_producto p ON p.id = l.producto_id;

CREATE OR REPLACE VIEW vw_temperaturas AS
SELECT s.codigo AS sensor, s.ubicacion, t.fecha_hora, DATE(t.fecha_hora) AS dia, HOUR(t.fecha_hora) AS hora,
       t.temperatura, t.humedad, t.fuera_rango
FROM lacteos_lecturatemperatura t JOIN lacteos_sensor s ON s.id = t.sensor_id;

CREATE OR REPLACE VIEW vw_entregas AS
SELECT e.codigo, pr.codigo AS proveedor, pr.tipo AS tipo_proveedor, e.fecha_hora_llegada, DATE(e.fecha_hora_llegada) AS dia,
       e.litros, e.temperatura_llegada, e.estado,
       TIMESTAMPDIFF(MINUTE, e.fecha_hora_llegada, e.fecha_hora_fin_recepcion) AS minutos_recepcion
FROM lacteos_entregaleche e JOIN lacteos_proveedor pr ON pr.id = e.proveedor_id;

CREATE OR REPLACE VIEW vw_despachos AS
SELECT d.codigo, c.codigo AS cliente, c.tipo AS tipo_cliente, d.politica, d.origen_decision, d.fecha_programada,
       DATE(d.fecha_programada) AS dia, d.fecha_salida, d.fecha_entrega, d.estado, d.km, d.costo, d.co2_kg,
       d.temp_max_transito, d.a_tiempo, d.tiempo_planificacion_min,
       (SELECT SUM(x.cantidad) FROM lacteos_despacholinea x WHERE x.despacho_id = d.id) AS unidades,
       (SELECT AVG(x.vida_restante_dias) FROM lacteos_despacholinea x WHERE x.despacho_id = d.id) AS vida_media_al_cliente
FROM lacteos_despacho d JOIN lacteos_cliente c ON c.id = d.cliente_id;

CREATE OR REPLACE VIEW vw_calendario AS
SELECT DISTINCT DATE(fecha) AS dia FROM lacteos_movimientoinventario;
