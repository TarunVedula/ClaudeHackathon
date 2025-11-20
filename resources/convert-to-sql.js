#!/usr/bin/env node

/**
 * Usage:
 * 1. Save this file as, for example, `importCameras.js`.
 * 2. Run `npm init -y` (if you haven't already) to set up a Node project.
 * 3. Run `chmod +x importCameras.js` to make it executable (optional).
 * 4. Execute `node importCameras.js` (or `./importCameras.js`) to output the SQL.
 * 
 * Note: This script has been updated to match the new schema with latitude/longitude columns.
 * Descriptions will be empty initially and populated by the Python script using Anthropic Claude.
 */

const fs = require('fs');
const path = require('path');

// Adjust this path if cameras.json is in a different directory
const filePath = path.join(__dirname, 'cameras.json');

// Read the JSON file
fs.readFile(filePath, 'utf8', (err, data) => {
  if (err) {
    console.error('Error reading cameras.json:', err);
    process.exit(1);
  }

  let cameras;
  try {
    cameras = JSON.parse(data);
  } catch (parseErr) {
    console.error('Error parsing JSON:', parseErr);
    process.exit(1);
  }

  // Build the VALUES clauses
  // Description will be populated by the Python script using Anthropic Claude
  const values = cameras.map((cam) => {
    const { id, lat, lng } = cam;

    // Be sure to handle any special characters or SQL escaping, if necessary.
    // For simplicity, we assume `id`, `lat`, and `lng` are well-formed.
    return `('${id}', ${lat}, ${lng}, ST_GeogFromText('SRID=4326;POINT(${lng} ${lat})'))`;
  });

  // Create the SQL insert statement
  const sql = `
INSERT INTO cameras (camera_id, latitude, longitude, location)
VALUES
${values.join(',\n')}
ON CONFLICT (camera_id) DO UPDATE SET
  latitude = EXCLUDED.latitude,
  longitude = EXCLUDED.longitude,
  location = EXCLUDED.location;
`;

  // Output the SQL
  console.log(sql);
});

