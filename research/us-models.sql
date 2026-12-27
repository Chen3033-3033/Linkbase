-- Linkbase model definitions. Use the models command for registration in a live catalog.
-- Each numbered example is independent. Keys describe the chosen subset only.
PRAGMA foreign_keys = ON;
BEGIN;

-- 01 Census ACS. A variable name has meaning within a release.
CREATE TABLE acs_variable (
    vintage INTEGER, dataset TEXT, variable TEXT, label TEXT NOT NULL,
    PRIMARY KEY (vintage, dataset, variable)
) STRICT, WITHOUT ROWID;

-- 02 FRED. Keep successive releases of the same observation.
CREATE TABLE fred_value (
    series TEXT, observed_on TEXT, vintage TEXT, value REAL,
    PRIMARY KEY (series, observed_on, vintage)
) STRICT, WITHOUT ROWID;

-- 03 BLS. Preserve non-monthly period codes.
CREATE TABLE bls_value (
    series TEXT, year INTEGER, period TEXT, value REAL,
    PRIMARY KEY (series, year, period)
) STRICT, WITHOUT ROWID;

-- 04 BEA. A dataset owns its parameter definitions.
CREATE TABLE bea_parameter (
    dataset TEXT, parameter TEXT, description TEXT,
    PRIMARY KEY (dataset, parameter)
) STRICT, WITHOUT ROWID;

-- 05 EIA. A dimension's codes belong to a particular route.
CREATE TABLE eia_facet (
    route TEXT, facet TEXT, code TEXT, label TEXT,
    PRIMARY KEY (route, facet, code)
) STRICT, WITHOUT ROWID;

-- 06 Treasury. Store the field dictionary independently of rows.
CREATE TABLE fiscal_field (
    endpoint TEXT, field TEXT, label TEXT, data_type TEXT,
    PRIMARY KEY (endpoint, field)
) STRICT, WITHOUT ROWID;

-- 07 SEC. Dictionary of concepts reported by each filer, not individual filings.
CREATE TABLE edgar_measure (
    cik TEXT, taxonomy TEXT, concept TEXT, unit TEXT,
    PRIMARY KEY (cik, taxonomy, concept, unit)
) STRICT, WITHOUT ROWID;

-- 08 USGS Water. A station can have multiple series.
CREATE TABLE water_series (
    series TEXT PRIMARY KEY, station TEXT NOT NULL, parameter TEXT NOT NULL, unit TEXT
) STRICT, WITHOUT ROWID;
CREATE INDEX water_by_station ON water_series (station, parameter);

-- 09 NCBI. Directed record links, with database-scoped IDs.
CREATE TABLE ncbi_link (
    src_db TEXT, src_id TEXT, relation TEXT, dst_db TEXT, dst_id TEXT,
    PRIMARY KEY (src_db, src_id, relation, dst_db, dst_id)
) STRICT, WITHOUT ROWID;
CREATE INDEX ncbi_reverse ON ncbi_link (dst_db, dst_id);

-- 10 ClinicalTrials.gov. Identity and display label.
CREATE TABLE trial (
    nct_id TEXT PRIMARY KEY, brief_title TEXT
) STRICT, WITHOUT ROWID;

-- 11 openFDA. Keep multiple identifiers and their namespaces.
CREATE TABLE fda_identifier (
    dataset TEXT, record_id TEXT, scheme TEXT, code TEXT,
    PRIMARY KEY (dataset, record_id, scheme, code)
) STRICT, WITHOUT ROWID;
CREATE INDEX fda_by_code ON fda_identifier (scheme, code);

-- 12 USAspending. One selected spending measure, in integer cents.
CREATE TABLE agency_total (
    agency TEXT, fiscal_year INTEGER, category TEXT, cents INTEGER NOT NULL,
    PRIMARY KEY (agency, fiscal_year, category)
) STRICT, WITHOUT ROWID;

-- 13 EPA AQS. Sites belong to counties. Both lookups use the same index.
CREATE TABLE aqs_county (
    state TEXT, county TEXT, PRIMARY KEY (state, county)
) STRICT, WITHOUT ROWID;
CREATE TABLE aqs_site (
    state TEXT, county TEXT, site TEXT, PRIMARY KEY (state, county, site),
    FOREIGN KEY (state, county) REFERENCES aqs_county (state, county)
) STRICT, WITHOUT ROWID;
CREATE TABLE aqs_sample (
    sample_id TEXT PRIMARY KEY, state TEXT NOT NULL, county TEXT NOT NULL,
    site TEXT NOT NULL, parameter TEXT NOT NULL, measured_at TEXT NOT NULL, value REAL,
    FOREIGN KEY (state, county) REFERENCES aqs_county (state, county),
    FOREIGN KEY (state, county, site) REFERENCES aqs_site (state, county, site)
) STRICT, WITHOUT ROWID;
CREATE INDEX aqs_location ON aqs_sample (state, county, site);

-- 14 NOAA CDO. Available measurements per station within a dataset.
CREATE TABLE cdo_availability (
    dataset TEXT, station TEXT, datatype TEXT,
    PRIMARY KEY (dataset, station, datatype)
) STRICT, WITHOUT ROWID;

-- 15 Urban Institute. One school directory snapshot per year.
CREATE TABLE school_directory (
    school_id TEXT, school_year INTEGER, name TEXT, PRIMARY KEY (school_id, school_year)
) STRICT, WITHOUT ROWID;

-- 16 Library of Congress. Distinguish catalog items from digital resources.
CREATE TABLE loc_item (item_id TEXT PRIMARY KEY, title TEXT) STRICT, WITHOUT ROWID;
CREATE TABLE loc_resource (
    item_id TEXT REFERENCES loc_item (item_id), resource_url TEXT, PRIMARY KEY (item_id, resource_url)
) STRICT, WITHOUT ROWID;

-- 17 Data.gov. Keep a stable catalog ID when a title changes.
CREATE TABLE data_gov_record (
    catalog_id TEXT PRIMARY KEY, title TEXT NOT NULL, publisher TEXT
) STRICT, WITHOUT ROWID;

-- 18 FDIC. Retain historical names as dated observations.
CREATE TABLE bank_snapshot (
    certificate TEXT, as_of TEXT, bank_name TEXT NOT NULL, PRIMARY KEY (certificate, as_of)
) STRICT, WITHOUT ROWID;

-- 19 OpenAlex. Byline order is local to a work.
CREATE TABLE authorship (
    work_id TEXT, position INTEGER CHECK (position > 0), author_id TEXT,
    PRIMARY KEY (work_id, position)
) STRICT, WITHOUT ROWID;
CREATE INDEX works_by_author ON authorship (author_id);

-- 20 National Park Service. Scope park codes to a single directory snapshot.
CREATE TABLE park (park_code TEXT PRIMARY KEY, name TEXT NOT NULL) STRICT, WITHOUT ROWID;

-- 21 USGS scenario feed. Preserve event time across revisions.
CREATE TABLE scenario_revision (
    event_id TEXT, updated_ms INTEGER, event_ms INTEGER, magnitude REAL,
    PRIMARY KEY (event_id, updated_ms)
) STRICT, WITHOUT ROWID;

-- 22 USDA FDC. Describe a data product separately from its individual foods.
CREATE TABLE food_data_type (
    type_name TEXT PRIMARY KEY, definition TEXT, source TEXT, update_frequency TEXT
) STRICT, WITHOUT ROWID;
COMMIT;
