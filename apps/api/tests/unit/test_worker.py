from app.worker import WorkerSettings


def test_worker_espera_o_redis_em_um_pico_de_uso() -> None:
    # Com 1 s, o padrão, o worker morria no meio de uma mensagem e ninguém o religava
    assert WorkerSettings.redis_settings.conn_timeout >= 10
