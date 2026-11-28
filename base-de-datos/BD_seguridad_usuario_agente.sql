-- =================================================================
-- OPCIONAL (recomendado en producción): usuario de MÍNIMO PRIVILEGIO para el agente de IA.
-- Ejecutar como root DESPUÉS de BD_agente_ia.sql.
--
-- El agente solo necesita LEER e INSERTAR en la auditoría; no recibe UPDATE ni DELETE sobre
-- access_logs, de modo que la inmutabilidad no depende solo de los triggers.
-- Cambia la contraseña y usa luego en agente-ia/.env:
--   AGENTE_DB_URL=mysql+pymysql://agente_ia:LA_CLAVE@localhost:3306/MachineCitasMedicasSanGenaro
-- =================================================================
USE MachineCitasMedicasSanGenaro;

CREATE USER IF NOT EXISTS 'agente_ia'@'localhost' IDENTIFIED BY 'CAMBIA_ESTA_CLAVE_2026!';

GRANT SELECT, INSERT          ON MachineCitasMedicasSanGenaro.access_logs    TO 'agente_ia'@'localhost';
GRANT SELECT, INSERT          ON MachineCitasMedicasSanGenaro.anomaly_alerts TO 'agente_ia'@'localhost';
GRANT UPDATE (revisada)       ON MachineCitasMedicasSanGenaro.anomaly_alerts TO 'agente_ia'@'localhost';
GRANT SELECT, INSERT, UPDATE  ON MachineCitasMedicasSanGenaro.audit_chain    TO 'agente_ia'@'localhost';
FLUSH PRIVILEGES;

-- Verificación: debe mostrar solo SELECT/INSERT sobre access_logs
SHOW GRANTS FOR 'agente_ia'@'localhost';
