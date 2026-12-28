"""The program repeats what the user corrects, only when corrections agree."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from unittest.mock import patch

import cv2
import numpy as np
import pytest
from PIL import Image

from core.ai_text_mask import grow_mask
from core.cleaning_manager import CleaningManager
from core.correction_memory import CorrectionMemory, mark_manual, needed_growth, save_training_sample
from core.typography_manager import DEFAULT_STYLE

PROJECT = "Manhwas/Obra"


def box(number=0, *, text="Hola, ¿qué tal?", kind="dialogue", width=300, height=160, manual=(), **style):
    region = {"id": f"r{number}", "x": 40, "y": 40, "width": width, "height": height, "applied_text": text,
              "balloon_kind": kind, "balloon_kind_detected": kind, "style": {**DEFAULT_STYLE, **style}}
    mark_manual(region, manual)
    return region


@pytest.fixture
def memory(tmp_path):
    return CorrectionMemory(tmp_path / "Learning" / "corrections.json")


def teach(memory, count, start=0, **values):
    for number in range(start, start + count):
        memory.learn_region(PROJECT, f"id{number}", box(number, **values), 1000)


def test_three_matching_corrections_make_a_suggestion_and_two_do_not(memory):
    teach(memory, 2, manual=["font"], font_family="Wild Words")
    assert memory.suggest_style(PROJECT, "new", box(), 1000) is None
    teach(memory, 1, start=2, manual=["font"], font_family="Wild Words")
    choice = memory.suggest_style(PROJECT, "new", box(), 1000)
    assert choice["groups"] == ["font"] and choice["style"]["font_family"] == "Wild Words"
    assert choice["count"] == 3
    # Unattended use asks for more evidence.
    assert memory.suggest_style(PROJECT, "new", box(), 1000, automatic=True) is None
    # Another project learns nothing from this one.
    assert memory.suggest_style("Manhwas/Otra", "new", box(), 1000) is None


def test_contradictory_corrections_suggest_nothing(memory):
    teach(memory, 3, manual=["font"], font_family="Wild Words")
    teach(memory, 3, start=3, manual=["font"], font_family="Comic Neue")
    assert memory.suggest_style(PROJECT, "new", box(), 1000) is None


def test_size_follows_page_resolution_and_shouts_do_not_teach_dialogue(memory):
    teach(memory, 4, manual=["size"], font_size=24)
    choice = memory.suggest_style(PROJECT, "new", box(width=600, height=320), 2000)
    assert choice["style"] == {"font_size": 48}
    assert memory.suggest_style(PROJECT, "new", box(text="¡NOOO!"), 1000) is None


def test_manual_choices_are_never_overridden(memory):
    teach(memory, 4, manual=["font", "size"], font_family="Wild Words", font_size=24)
    choice = memory.suggest_style(PROJECT, "new", box(manual=["font"], font_family="Mía"), 1000)
    assert choice["groups"] == ["size"]


def test_undone_correction_is_withdrawn_but_exported_defaults_outvote_exceptions(memory):
    teach(memory, 3, manual=["font"], font_family="Wild Words")
    memory.learn_region(PROJECT, "id0", box(0), 1000)
    assert memory.counts(PROJECT) == (2, 0)
    teach(memory, 3, manual=["font"], font_family="Wild Words")
    for number in range(10, 20):
        memory.learn_region(PROJECT, f"id{number}", box(number), 1000, kept=True)
    assert memory.suggest_style(PROJECT, "new", box(), 1000) is None


def test_kind_and_role_are_learned_and_a_deleted_role_is_not_suggested(memory):
    for number in range(4):
        region = box(number, text="¡Corre!", manual=["font"], font_family="Impacta")
        region.update(balloon_kind="shout", balloon_kind_manual=True, font_role="Grito")
        memory.learn_region(PROJECT, f"id{number}", region, 1000)
    new = box(text="¡Cuidado!")
    assert memory.suggest_kind(PROJECT, "new", new, 1000) == ("shout", 4)
    new["balloon_kind"] = "shout"
    assert memory.suggest_style(PROJECT, "new", new, 1000, roles=("Grito",))["role"] == "Grito"
    assert memory.suggest_style(PROJECT, "new", new, 1000, roles=()) is None


def test_memory_survives_restart_a_broken_file_and_can_forget(memory):
    teach(memory, 3, manual=["font"], font_family="Wild Words")
    memory.save()
    again = CorrectionMemory(memory.path)
    assert again.counts(PROJECT) == (3, 0)
    again.forget(PROJECT)
    again.save()
    assert CorrectionMemory(memory.path).counts(PROJECT) == (0, 0)
    memory.path.write_text("{roto", encoding="utf-8")
    assert CorrectionMemory(memory.path).automatic


def ring_masks(extra):
    automatic = np.zeros((80, 80), np.uint8)
    automatic[30:50, 30:50] = 255
    return automatic, cv2.dilate(automatic, np.ones((2 * extra + 1, 2 * extra + 1), np.uint8))


def test_needed_growth_measures_ink_not_the_brush():
    automatic, _ = ring_masks(0)
    _, painted = ring_masks(12)
    rgb = np.full((80, 80, 3), 255, np.uint8)
    rgb[27:53, 27:53] = 0  # ink reaches three pixels past the mask
    assert needed_growth(automatic, painted, 0, rgb, (255, 255, 255)) in (3, 4)
    assert needed_growth(automatic, automatic) == 0
    far = automatic.copy()
    far[70:78, 2:10] = 255
    assert needed_growth(automatic, far) is None  # a missed letter, not a margin
    erased = automatic.copy()
    erased[30:50, 45:50] = 0
    assert needed_growth(automatic, erased) is None
    assert needed_growth(automatic, erased, applied=4) == 2


def test_margin_needs_repeated_corrections(memory):
    for number in range(2):
        memory.learn_mask(PROJECT, f"m{number}", "solid_fill", 3, True)
    assert memory.mask_growth(PROJECT) == {}
    memory.learn_mask(PROJECT, "m2", "solid_fill", 3, True)
    assert memory.mask_growth(PROJECT) == {"flat": 3}
    for number in range(20):
        memory.learn_mask(PROJECT, f"ok{number}", "solid_fill", 0, False)
    assert memory.mask_growth(PROJECT) == {}


def balloon():
    page = np.full((240, 320, 3), 120, np.uint8)
    cv2.ellipse(page, (160, 120), (120, 80), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(page, (160, 120), (120, 80), 0, 0, 360, (0, 0, 0), 3)
    cv2.rectangle(page, (60, 110), (260, 130), (0, 0, 0), -1)
    return page


def test_learned_margin_never_reaches_the_balloon_outline():
    page = balloon()
    mask = np.zeros(page.shape[:2], np.uint8)
    mask[109:132, 59:262] = 255
    selection = np.zeros_like(mask)
    selection[60:180, 50:270] = 255
    grown = grow_mask(page, mask, selection, 6, (255, 255, 255))
    assert np.count_nonzero(grown) > np.count_nonzero(mask)
    outline = np.zeros_like(mask)
    cv2.ellipse(outline, (160, 120), (120, 80), 0, 0, 360, 255, 1)
    assert not np.any(grown[outline > 0])
    assert np.array_equal(grow_mask(page, mask, selection, 0, (255, 255, 255)), mask)


def test_margin_changes_the_mask_cache_key_only_when_present(tmp_path):
    path = tmp_path / "p.png"
    Image.new("RGB", (50, 50)).save(path)
    manager = CleaningManager(tmp_path)
    region = {"x": 1, "y": 2, "width": 30, "height": 20}
    plain = manager._mask_cache_key(path, [region])
    assert plain[-1] == ((1, 2, 30, 20),)
    assert manager._mask_cache_key(path, [{**region, "mask_growth": {"flat": 2}}]) != plain


def test_training_samples_are_limited(tmp_path):
    automatic, final = ring_masks(2)
    for number in range(4):
        save_training_sample(tmp_path / "Masks", f"s{number}", np.zeros((80, 80, 3), np.uint8), automatic, final, limit=2)
    assert len(list((tmp_path / "Masks").glob("*.png"))) == 6


@pytest.fixture
def window(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from core.project_manager import Page
    from test_strip_view import app_wait
    from ui.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "data"))
    path = tmp_path / "p.png"
    Image.fromarray(np.full((1000, 1000, 3), 255, np.uint8)).save(path)
    with (patch.object(MainWindow, "_offer_recovery"), patch.object(MainWindow, "_import_legacy_profiles_async"),
          patch.object(MainWindow, "_warm_up_models"), patch.object(MainWindow, "_check_for_updates"),
          patch.object(MainWindow, "ASK_BEFORE_DISCARD", False)):
        window = MainWindow()
        window.show()
        window.project.pages = [Page(path.name, path, 1000, 1000)]
        window.images_panel.refresh_pages(window.project.pages)
        window._set_page(0)
        app_wait(app, lambda: window._displayed_page_path == path)
        yield window
        window.close()


def show(window, regions):
    for number, region in enumerate(regions):
        region.update(y=20 + 180 * number, balloon_kind_source="detected")
    window._show_regions(regions)


def select(window, *indices):
    window.layers.set_selected_indices(list(indices), indices[-1])
    window._layer_selected(indices[-1])


def test_batch_edit_changes_only_the_edited_value(window):
    show(window, [box(0, font_family="DejaVu Sans", text_case="upper", font_weight=900),
                  box(1, font_family="DejaVu Serif", text_case="original", font_weight=400)])
    select(window, 0, 1)
    window.text_panel.size.setValue(28)
    first, second = (region["style"] for region in window.regions)
    assert first["font_size"] == second["font_size"] == 28
    assert (first["text_case"], first["font_weight"]) == ("upper", 900)
    assert (second["text_case"], second["font_weight"]) == ("original", 400)
    assert second["font_family"] == "DejaVu Serif"
    assert all(region["user_style"] == ["size"] for region in window.regions)


def test_correct_three_boxes_and_the_fourth_is_suggested_applied_and_undone(window):
    show(window, [box(number) for number in range(5)])
    select(window, 4)
    assert window.text_panel.learned_row.isHidden()
    for number in range(3):
        select(window, number)
        window.text_panel.size.setValue(24)
    window._commit_debounced_state()
    window._learn_typesetting()
    select(window, 4)
    assert not window.text_panel.learned_row.isHidden()
    assert "24 px" in window.text_panel.learned_label.text() and "3 correcciones" in window.text_panel.learned_label.text()
    window.text_panel.learned_apply.click()
    assert window.regions[4]["style"]["font_size"] == 24 and window.regions[3]["style"]["font_size"] == 36
    # What the program applied is not counted as another correction.
    window._learn_typesetting()
    assert window.learning.counts("general")[0] == 3
    window.undo()
    assert window.regions[4]["style"]["font_size"] == 36
    window._apply_learned_to_chapter()
    assert [region["style"]["font_size"] for region in window.regions] == [24] * 5
    select(window, 4)
    assert window.text_panel.learned_apply.isHidden()
    window.text_panel.learned_ignore.click()
    assert window.regions[4]["style"]["font_size"] == 36
    assert window.text_panel.learned_row.isHidden()


def test_translation_uses_what_was_learned_only_with_enough_evidence(window):
    show(window, [box(number) for number in range(5)])
    for number in range(20, 25):
        window.learning.learn_region("general", f"old{number}", box(number, manual=["size"], font_size=24), 1000)
    window._show_translations([("r1", "¿Cómo va todo?")])
    assert [region["style"]["font_size"] for region in window.regions] == [36, 24, 36, 36, 36]
    window.learning.set_automatic(False)
    window._show_translations([("r2", "¿Cómo va todo?")])
    assert window.regions[2]["style"]["font_size"] == 36


def test_new_mask_stroke_keeps_the_text_already_erased(window):
    key = window._active_key()
    mask = np.full((30, 100), 255, np.uint8)
    target = {"x": 95, "y": 95, "width": 120, "height": 50}
    entry = {"x": 100, "y": 100, "mask": mask, "target": target, "method": "solid_fill", "fill_color": [255, 255, 255]}
    patch_mask = np.zeros((50, 120), np.uint8)
    patch_mask[5:35, 5:105] = 255
    window.clean_results[key] = {"patches": [{
        "x": 95, "y": 95, "mask": patch_mask, "pixels": np.zeros((50, 120, 3), np.uint8),
        "kind": "automatic", "target": target}]}
    window._quality_review_entries[key] = [entry]
    window._add_mask_brush_stroke({"x": 190, "y": 110, "mask": np.full((12, 20), 255, np.uint8)})
    entries = window._pending_clean_plan["plan"]["entries"]
    assert [item.get("method") for item in entries] == ["solid_fill", None]
    assert np.array_equal(entries[0]["mask"], mask)
    # A second stroke does not add the same mask twice.
    window._add_mask_brush_stroke({"x": 150, "y": 125, "mask": np.full((12, 20), 255, np.uint8)})
    assert [item.get("method") for item in entries] == ["solid_fill", None, None]
    # Applying it teaches the memory and leaves a sample for training.
    automatic = window._pending_clean_plan["automatic"]
    window._learn_masks(key, automatic, entries)
    window.io_pool.waitForDone()
    assert len(list((window.learning.path.parent / "Masks").glob("*.png"))) == 3
    window.cancel_clean_mask_preview(silent=True)
    # A reopened project has no reviewed masks: the patch itself is used.
    window._quality_review_entries.clear()
    window._add_mask_brush_stroke({"x": 190, "y": 110, "mask": np.full((12, 20), 255, np.uint8)})
    assert np.count_nonzero(window._pending_clean_plan["plan"]["entries"][0]["mask"]) == mask.size


def test_settings_show_and_forget_what_was_learned(window):
    from ui.settings_dialog import SettingsDialog
    for number in range(3):
        window.learning.learn_region("general", f"i{number}", box(number, manual=["size"], font_size=24), 1000)
    dialog = SettingsDialog(window.settings.data, window.credentials, window.font_profiles, False, window,
                            learning=window.learning)
    profile = dialog.profile_settings
    assert "3 caja(s)" in profile.learned_summary.text()
    from PySide6.QtWidgets import QMessageBox

    def answer(role):
        return lambda box: next(b for b in box.buttons() if box.buttonRole(b) == role).click()

    with patch.object(QMessageBox, "exec", answer(QMessageBox.RejectRole)):
        profile.forget_learned_button.click()
    assert window.learning.counts("general") != (0, 0)
    with patch.object(QMessageBox, "exec", answer(QMessageBox.DestructiveRole)):
        profile.forget_learned_button.click()
    assert window.learning.counts("general") == (0, 0)
    dialog.close()


def test_what_the_program_chose_is_never_evidence(memory):
    for number in range(8):
        memory.learn_region(PROJECT, f"kept{number}", box(number, font_family="Vieja"), 1000, kept=True)
    assert memory.suggest_style(PROJECT, "new", box(font_family="Nueva"), 1000, automatic=True) is None
    memory.forget(PROJECT)
    # Correcting the size says nothing in favour of the font those boxes had.
    teach(memory, 4, manual=["size"], font_family="Vieja", font_size=24)
    assert memory.suggest_style(PROJECT, "new", box(font_family="Nueva"), 1000)["groups"] == ["size"]
    learned = {**box(50, font_size=24), "learned_style": ["size"]}
    memory.learn_region(PROJECT, "learned", learned, 1000, kept=True)
    assert "learned" not in memory._examples(PROJECT, "typesetting")


def test_forgetting_lasts_until_a_box_changes(memory):
    teach(memory, 3, manual=["size"], font_size=24)
    memory.forget(PROJECT)
    teach(memory, 3, manual=["size"], font_size=24)
    assert memory.counts(PROJECT) == (0, 0) and not memory.has_examples(PROJECT)
    teach(memory, 1, manual=["size"], font_size=30)
    assert memory.counts(PROJECT) == (1, 0)


def test_an_unreadable_memory_is_kept_aside(memory):
    memory.path.parent.mkdir(parents=True)
    memory.path.write_text("{roto", encoding="utf-8")
    CorrectionMemory(memory.path)
    assert memory.path.with_name("corrections.json.danado").read_text(encoding="utf-8") == "{roto"


def test_a_margin_that_works_stays_and_reapplying_does_not_unsay_it(memory):
    for number in range(3):
        memory.learn_mask(PROJECT, f"m{number}", "solid_fill", 3, True)
    memory.learn_mask(PROJECT, "m0", "solid_fill", 0, False)
    assert memory.learned_mask(PROJECT, "m0")["growth"] == 3
    for number in range(40):
        memory.learn_mask(PROJECT, f"ok{number}", "solid_fill", 3, False)
    assert memory.mask_growth(PROJECT) == {"flat": 3}
    for number in range(3):
        memory.learn_mask(PROJECT, f"art{number}", "lama", 6, True)
    assert memory.mask_growth(PROJECT)["art"] == 3


def test_size_corrected_after_unifying_the_chapter_is_the_one_learned(window):
    from core.chapter_font_size import unify_chapter_font_size
    show(window, [box(number) for number in range(5)])
    unify_chapter_font_size(window.page_regions, 22)
    for number in range(3):
        select(window, number)
        window.text_panel.size.setValue(28)
    window._learn_typesetting()
    select(window, 4)
    assert "28 px" in window.text_panel.learned_label.text()


def test_chapter_apply_respects_looks_made_before_this_version(window):
    show(window, [box(0, font_family="MiFuente", font_size=50), box(1)])
    for number in range(20, 26):
        window.learning.learn_region("general", f"o{number}", box(
            number, manual=["font", "size"], font_family="DejaVu Serif", font_size=24), 1000)
    window._apply_learned_to_chapter()
    assert [(region["style"]["font_family"], region["style"]["font_size"]) for region in window.regions] == [
        ("MiFuente", 50), ("DejaVu Serif", 24)]


def test_removing_a_learned_style_keeps_later_edits(window):
    show(window, [box(0, text="¡Corre!")])
    for number in range(6):
        region = box(20 + number, text="¡Corre!")
        region.update(balloon_kind="shout", balloon_kind_manual=True)
        window.learning.learn_region("general", f"s{number}", region, 1000)
    before = dict(window.regions[0]["style"])
    select(window, 0)
    window._apply_learned_to_selection()
    assert window.regions[0]["balloon_kind"] == "shout"
    window.text_panel.rotation.setValue(33)
    window._ignore_learned()
    region = window.regions[0]
    assert region["balloon_kind"] == "dialogue" and region["style"]["rotation"] == 33
    assert region["style"]["font_family"] == before["font_family"]


def test_looking_at_a_font_is_not_choosing_it(window):
    show(window, [box(0, font_family="DejaVu Sans")])
    select(window, 0)
    window.text_panel.ensure_fonts_loaded()
    window.text_panel._emit_live_font_preview("Liberation Sans")
    assert "user_style" not in window.regions[0]
    window._typography_live_changed({**window.text_panel.values(), "font_family": "Liberation Sans"})
    assert window.regions[0]["user_style"] == ["font"]


def test_presets_and_pasted_effects_count_as_manual(window):
    show(window, [box(0), box(1)])
    select(window, 0)
    window._apply_effect_preset("x", {**DEFAULT_STYLE, "font_size": 50, "stroke_width": 5})
    assert window.regions[0]["user_style"] == ["stroke", "size"]
    window._copy_effects()
    select(window, 1)
    window._paste_effects()
    assert window.regions[1]["user_style"] == ["stroke"]
