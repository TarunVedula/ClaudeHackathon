-- Enable extensions if not already enabled
CREATE EXTENSION IF NOT EXISTS postgis;

-- Create cameras table with location stored as lat/lon columns for easier access
-- Using text descriptions instead of embeddings since we're using Anthropic only
CREATE TABLE cameras (
    camera_id    UUID          PRIMARY KEY,
    last_updated TIMESTAMP     NOT NULL DEFAULT '1970-01-01 00:00:00',
    latitude     FLOAT         NOT NULL DEFAULT 0,
    longitude    FLOAT         NOT NULL DEFAULT 0,
    location     GEOGRAPHY(Point, 4326) 
                 NOT NULL 
                 DEFAULT 'SRID=4326;POINT(0 0)'::geography,
    description  TEXT          -- Claude-generated description of the camera scene
);

-- Optional spatial index on location, if you need geospatial queries
CREATE INDEX cameras_location_idx 
    ON cameras 
    USING GIST (location);

-- Full-text search index on description for basic text matching
CREATE INDEX cameras_description_idx 
    ON cameras 
    USING gin(to_tsvector('english', description));

-- Function to search cameras using full-text search (fallback)
CREATE OR REPLACE FUNCTION search_cameras_text(
    search_query TEXT,
    match_count INT DEFAULT 25
)
RETURNS TABLE (
    camera_id UUID,
    latitude FLOAT,
    longitude FLOAT,
    rank FLOAT
)
LANGUAGE sql STABLE
AS $$
    SELECT
        cameras.camera_id,
        cameras.latitude,
        cameras.longitude,
        ts_rank(to_tsvector('english', cameras.description), plainto_tsquery('english', search_query)) AS rank
    FROM cameras
    WHERE cameras.description IS NOT NULL 
      AND cameras.description != ''
      AND to_tsvector('english', cameras.description) @@ plainto_tsquery('english', search_query)
    ORDER BY rank DESC
    LIMIT match_count;
$$;

