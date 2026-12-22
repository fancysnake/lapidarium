from lapidarium.mills.schema import lighten


def pytest_runtest_setup():
    lighten.cache_clear()
