import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("preflight", Path(__file__).resolve().parents[2] / "scripts" / "preflight.py")
preflight = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preflight)

GOOD = {
    "APP_ENV": "production", "APP_SECRET_KEY": "kJ8s2LmQ9xVbN4tR7yU1wE6pA3dF5gH0zXcVbN8mQ2", "POSTGRES_PASSWORD": "Xk29sLq7Rt4Wm8Zp3Vb6Nc1",
    "SESSION_COOKIE_SECURE": "true", "APP_DOMAIN": "contabilidad.miestudio.com.do", "ALLOWED_ORIGINS": "https://contabilidad.miestudio.com.do",
    "ACME_EMAIL": "a@b.do", "CADDYFILE": "./deploy/Caddyfile.prod", "BACKUP_PASSPHRASE": "q8Zr2Lm5Xv9Tn3Wb7Yc1Ks4Pd6",
}


def _errors(env):
    return [m for level, m in preflight.check(env) if level == "ERROR"]


def test_good_config_has_no_errors():
    assert _errors(GOOD) == []


def test_each_dangerous_value_is_an_error():
    bad = {
        "APP_ENV": "development", "APP_SECRET_KEY": "CAMBIAR_genera_una_clave_de_al_menos_32_caracteres", "POSTGRES_PASSWORD": "CAMBIAR",
        "SESSION_COOKIE_SECURE": "false", "APP_DOMAIN": "localhost", "ALLOWED_ORIGINS": "http://localhost:8080",
        "CADDYFILE": "./deploy/Caddyfile", "BACKUP_PASSPHRASE": "corta",
    }
    for key, value in bad.items():
        assert _errors({**GOOD, key: value}), key


def test_origin_must_match_domain_exactly():
    assert _errors({**GOOD, "ALLOWED_ORIGINS": "https://otro.com"})
    assert _errors({**GOOD, "ALLOWED_ORIGINS": "https://contabilidad.miestudio.com.do,http://x.com"})


def test_rate_limit_cannot_be_disabled_in_production():
    assert _errors({**GOOD, "RATE_LIMIT_ENABLED": "false"})


def test_env_parser_ignores_comments_and_strips_quotes():
    env = preflight.parse_env('# c\nA=1\nB="two"\n\nC = three\nbad line\n')
    assert env == {"A": "1", "B": "two", "C": "three"}
