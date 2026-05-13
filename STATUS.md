# Plugin Status & TODO

*Last updated: [current date]*

## Current Version
- Plugin: v0.1.0 (as per plugin.yaml)
- Rust binary: v0.1.0

## Functionality
- `caveman_compress`: Compresses text via Rust binary (fallback to Python)
- `caveman_health`: Checks health of Rust binary
- `/caveman_cleanup`: Removes plugin config on uninstall

## Configuration Options (from config.yaml)
- `binary_path`: Path to caveman-rs binary (default: ~/.local/bin/caveman-rs)
- `timeout`: Seconds before timeout (default: 30)
- `max_retries`: Max retry attempts (default: 3)
- `retry_delay`: Delay between retries in seconds (default: 1.0)
- `log_level`: Logging level (default: inherit from Hermes)

## Testing
- Run Python tests: `cd ~/.hermes/plugins/caveman-compression && python -m pytest test_plugin.py -v`
- Test manually:
  - `hermes tools caveman_compress --content "The quick brown fox jumps over the lazy dog"`
  - `hermes tools caveman_health`

## Known Issues
- Python fallback algorithm differs slightly from Rust (different punctuation handling)
- No input sanitization - potential security risk with malicious input
- Health check could be more comprehensive

## TODO
- [ ] Improve Python fallback to match Rust behavior
- [ ] Add input validation/sanitization
- [ ] Add more detailed health metrics
- [ ] Write comprehensive documentation
- [ ] Add more integration tests

## Recent Changes
See git history for detailed changes.