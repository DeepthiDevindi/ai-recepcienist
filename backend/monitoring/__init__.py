import json
import logging

logger = logging.getLogger("receptionist")
logger.propagate = False
logger.addHandler(logging.StreamHandler())


def event(level: int, name: str):
    logger.log(level, json.dumps({"level": logging.getLevelName(level), "event": name}))
