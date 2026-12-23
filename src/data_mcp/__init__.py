__version__ = "0.1.0"

import logging

# Заглушка, чтобы logging не ругался "No handlers" при выключенных логах.
logging.getLogger("data_mcp").addHandler(logging.NullHandler())