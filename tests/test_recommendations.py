from services import recommendations as r


def test_coastal_focus():
    f = r.derive_focus_areas("Coastal", "Tourism Driven", "Cyclone; Tsunami", 62)
    assert "Coastal Zone Management" in f
    assert "Early Warning Systems" in f   # hazard overlay
    assert "Smart Cities" in f            # urbanization overlay (>=40)


def test_mountainous_focus():
    f = r.derive_focus_areas("Mountainous and Hilly", "Agricultural",
                             "Landslides; Earthquake", 10)
    assert "Landslide Monitoring" in f
    assert "Precision Agriculture" in f   # economy overlay
    assert "Smart Cities" not in f        # below urban threshold
