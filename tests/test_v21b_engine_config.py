from pmdstudio.embedded_player import EmbeddedPlayer


def test_engine_config_is_remembered_without_a_dll(tmp_path):
    player = EmbeddedPlayer(str(tmp_path))
    assert player.set_engine_config(True, False, True, 250, 'LINEAR') is False   # no engine loaded yet
    assert player.engine_config == (True, False, True, 250, 'linear')
    player.set_engine_config(ssg_mix_percent=9999)
    assert player.engine_config[3] == 400
    assert EmbeddedPlayer.PPZ8_INTERP == {'none': 0, 'linear': 1, 'sinc': 2}
