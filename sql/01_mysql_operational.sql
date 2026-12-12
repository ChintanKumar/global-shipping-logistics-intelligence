-- SAFE TO RE-RUN: isolated shipping_ops database; does not drop the database.
CREATE DATABASE IF NOT EXISTS shipping_ops CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE shipping_ops;

CREATE TABLE IF NOT EXISTS customer (
 customer_id INT PRIMARY KEY, customer_name VARCHAR(120) NOT NULL,
 segment VARCHAR(30) NOT NULL, country VARCHAR(60) NOT NULL
);
CREATE TABLE IF NOT EXISTS carrier (
 carrier_id INT PRIMARY KEY, carrier_name VARCHAR(120) NOT NULL,
 home_region VARCHAR(40) NOT NULL, service_tier VARCHAR(30) NOT NULL
);
CREATE TABLE IF NOT EXISTS port (
 port_id INT PRIMARY KEY, port_code VARCHAR(12) NOT NULL UNIQUE,
 port_name VARCHAR(90) NOT NULL, country VARCHAR(60) NOT NULL, region VARCHAR(40) NOT NULL
);
CREATE TABLE IF NOT EXISTS vessel (
 vessel_id INT PRIMARY KEY, vessel_name VARCHAR(100) NOT NULL,
 imo_number VARCHAR(25) NOT NULL UNIQUE, capacity_teu INT NOT NULL,
 carrier_id INT NOT NULL, FOREIGN KEY(carrier_id) REFERENCES carrier(carrier_id)
);
CREATE TABLE IF NOT EXISTS route (
 route_id INT PRIMARY KEY, origin_port_id INT NOT NULL, destination_port_id INT NOT NULL,
 distance_nm INT NOT NULL, planned_transit_days INT NOT NULL,
 CONSTRAINT chk_diff_ports CHECK(origin_port_id <> destination_port_id),
 FOREIGN KEY(origin_port_id) REFERENCES port(port_id),
 FOREIGN KEY(destination_port_id) REFERENCES port(port_id)
);
CREATE TABLE IF NOT EXISTS shipment (
 shipment_id INT PRIMARY KEY, shipment_code VARCHAR(25) NOT NULL UNIQUE,
 customer_id INT NOT NULL, carrier_id INT NOT NULL, vessel_id INT NOT NULL, route_id INT NOT NULL,
 cargo_category VARCHAR(50) NOT NULL, weight_kg DECIMAL(12,2) NOT NULL,
 declared_value_usd DECIMAL(14,2) NOT NULL,
 ship_date DATE NOT NULL, eta_date DATE NOT NULL, delivered_date DATE NULL,
 status VARCHAR(30) NOT NULL, last_updated DATETIME NOT NULL,
 FOREIGN KEY(customer_id) REFERENCES customer(customer_id),
 FOREIGN KEY(carrier_id) REFERENCES carrier(carrier_id),
 FOREIGN KEY(vessel_id) REFERENCES vessel(vessel_id),
 FOREIGN KEY(route_id) REFERENCES route(route_id),
 CONSTRAINT chk_weight_positive CHECK(weight_kg > 0),
 CONSTRAINT chk_ship_etas CHECK(eta_date >= ship_date),
 INDEX idx_ship_updated(last_updated), INDEX idx_ship_route(route_id), INDEX idx_ship_carrier(carrier_id)
);
CREATE TABLE IF NOT EXISTS container (
 container_id INT PRIMARY KEY, container_code VARCHAR(24) NOT NULL UNIQUE,
 shipment_id INT NOT NULL, container_type VARCHAR(15) NOT NULL,
 gross_weight_kg DECIMAL(12,2) NOT NULL,
 FOREIGN KEY(shipment_id) REFERENCES shipment(shipment_id), INDEX idx_container_ship(shipment_id)
);
CREATE TABLE IF NOT EXISTS freight_charge (
 charge_id INT PRIMARY KEY, shipment_id INT NOT NULL,
 charge_type VARCHAR(40) NOT NULL, amount_usd DECIMAL(14,2) NOT NULL,
 invoice_date DATE NOT NULL, FOREIGN KEY(shipment_id) REFERENCES shipment(shipment_id),
 CONSTRAINT chk_nonnegative_charge CHECK(amount_usd >= 0), INDEX idx_charge_ship(shipment_id)
);
CREATE TABLE IF NOT EXISTS customs_clearance (
 clearance_id INT PRIMARY KEY, shipment_id INT NOT NULL UNIQUE,
 clearance_status VARCHAR(30) NOT NULL, inspection_flag BOOLEAN NOT NULL,
 held_days INT NOT NULL, cleared_date DATE NULL,
 FOREIGN KEY(shipment_id) REFERENCES shipment(shipment_id)
);
CREATE TABLE IF NOT EXISTS tracking_event (
 tracking_id INT PRIMARY KEY, shipment_id INT NOT NULL, port_id INT NOT NULL,
 event_type VARCHAR(40) NOT NULL, event_time DATETIME NOT NULL,
 FOREIGN KEY(shipment_id) REFERENCES shipment(shipment_id),
 FOREIGN KEY(port_id) REFERENCES port(port_id), INDEX idx_track_ship(shipment_id)
);
CREATE TABLE IF NOT EXISTS shipment_audit (
 audit_id BIGINT AUTO_INCREMENT PRIMARY KEY, shipment_id INT NOT NULL,
 old_status VARCHAR(30) NOT NULL, new_status VARCHAR(30) NOT NULL,
 changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(shipment_id) REFERENCES shipment(shipment_id)
);

DROP VIEW IF EXISTS vw_shipment_operational;
CREATE VIEW vw_shipment_operational AS
SELECT s.shipment_code,s.status,s.eta_date,s.delivered_date,c.customer_name,cr.carrier_name,
 po.port_name AS origin_port,pd.port_name AS destination_port,
 r.planned_transit_days,COALESCE(SUM(fc.amount_usd),0) total_charge_usd
FROM shipment s JOIN customer c ON s.customer_id=c.customer_id
JOIN carrier cr ON cr.carrier_id=s.carrier_id
JOIN route r ON r.route_id=s.route_id
JOIN port po ON po.port_id=r.origin_port_id JOIN port pd ON pd.port_id=r.destination_port_id
LEFT JOIN freight_charge fc ON fc.shipment_id=s.shipment_id
GROUP BY s.shipment_id,s.shipment_code,s.status,s.eta_date,s.delivered_date,c.customer_name,
 cr.carrier_name,po.port_name,pd.port_name,r.planned_transit_days;

DROP VIEW IF EXISTS vw_carrier_performance;
CREATE VIEW vw_carrier_performance AS
SELECT cr.carrier_name,COUNT(*) shipment_count,
 ROUND(AVG(CASE WHEN s.status='DELIVERED' AND s.delivered_date <= s.eta_date THEN 1.0 ELSE 0.0 END),3) on_time_rate
FROM carrier cr JOIN shipment s ON s.carrier_id=cr.carrier_id GROUP BY cr.carrier_id,cr.carrier_name;

DROP TRIGGER IF EXISTS trg_validate_shipment_before_insert;
DROP TRIGGER IF EXISTS trg_audit_shipment_status;
DROP FUNCTION IF EXISTS fn_total_freight;
DROP FUNCTION IF EXISTS fn_delay_days;
DROP PROCEDURE IF EXISTS sp_shipment_summary;
DROP PROCEDURE IF EXISTS sp_update_shipment_status;
DELIMITER $$
CREATE TRIGGER trg_validate_shipment_before_insert BEFORE INSERT ON shipment
FOR EACH ROW BEGIN
  IF NEW.weight_kg <= 0 OR NEW.declared_value_usd < 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Invalid nonpositive shipment weight or negative declared value';
  END IF;
END$$
CREATE TRIGGER trg_audit_shipment_status AFTER UPDATE ON shipment
FOR EACH ROW BEGIN
  IF NOT (OLD.status <=> NEW.status) THEN
    INSERT INTO shipment_audit(shipment_id,old_status,new_status)
    VALUES(NEW.shipment_id,OLD.status,NEW.status);
  END IF;
END$$
CREATE FUNCTION fn_total_freight(p_shipment_id INT) RETURNS DECIMAL(14,2)
READS SQL DATA
BEGIN
  DECLARE v_total DECIMAL(14,2);
  SELECT COALESCE(SUM(amount_usd),0) INTO v_total FROM freight_charge WHERE shipment_id=p_shipment_id;
  RETURN v_total;
END$$
CREATE FUNCTION fn_delay_days(p_shipment_id INT) RETURNS INT
READS SQL DATA
BEGIN
  DECLARE v_delay INT;
  SELECT GREATEST(DATEDIFF(COALESCE(delivered_date,CURDATE()),eta_date),0)
    INTO v_delay FROM shipment WHERE shipment_id=p_shipment_id;
  RETURN COALESCE(v_delay,0);
END$$
CREATE PROCEDURE sp_shipment_summary(IN p_code VARCHAR(25))
BEGIN
 SELECT s.shipment_code,s.status,s.eta_date,s.delivered_date,
  fn_total_freight(s.shipment_id) AS total_charges_usd,
  fn_delay_days(s.shipment_id) AS delay_days
 FROM shipment s WHERE s.shipment_code=p_code;
END$$
CREATE PROCEDURE sp_update_shipment_status(IN p_id INT, IN p_status VARCHAR(30))
BEGIN
 IF p_status NOT IN ('DELIVERED','DELAYED','CUSTOMS_HOLD','IN_TRANSIT') THEN
   SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Unsupported shipment status';
 END IF;
 UPDATE shipment SET status=p_status,last_updated=NOW() WHERE shipment_id=p_id;
END$$
DELIMITER ;
