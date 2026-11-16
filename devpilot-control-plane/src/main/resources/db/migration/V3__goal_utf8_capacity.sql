-- The contract permits 16384 Unicode codepoints, including four-byte characters.
ALTER TABLE analysis_task MODIFY goal MEDIUMTEXT NOT NULL;
