SELECT
    sensors.sensor_id,
    COUNT(readings.journal_seq) AS reading_count,
    MIN(readings.observed_at) AS first_observed_utc,
    MAX(readings.observed_at) AS last_observed_utc
FROM sensors
LEFT JOIN readings USING (sensor_id)
GROUP BY sensors.sensor_id
ORDER BY sensors.sensor_id;
