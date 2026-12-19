"""The TUI, driven by Textual's test pilot against fake screens: its keys do what they say."""
import asyncio
import datetime
import re
from pathlib import Path

import pytest

pytest.importorskip('textual')

import manager as m  # noqa: E402
from tui import ManagerApp, state_order  # noqa: E402

JD = '2459861'


def finish(state_dir, *steps):
    state_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime(2026, 10, 28, 12).isoformat()
    for step in steps:
        (state_dir / f'{step}.started').write_text(f'{stamp} {m.short_host()} 1\n')
        (state_dir / f'{step}.exit').write_text(f'0 {stamp}\n')


def drive(manager, *keys):
    """Start the app, let it load, press the keys (a list means: type these characters), and let it settle."""
    async def go():
        app = ManagerApp(manager)
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            for key in keys:
                await pilot.press(*key) if isinstance(key, list) else await pilot.press(key)
                await settle(app, pilot)
            return app
    return asyncio.run(go())


async def settle(app, pilot):
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
    await pilot.pause()


@pytest.fixture
def manager(config_path, screens):
    manager = m.Manager(m.Config.load(config_path), screens)
    m.add_to_queue(manager.config.nights_file, [JD])
    return manager


def test_toggling_auto_persists(manager):
    drive(manager, 'space')
    assert manager.auto
    drive(manager, 'space')
    assert not manager.auto


def test_start_launches_the_next_step(manager, screens):
    drive(manager, 's')
    assert [name for name, _, _ in screens.launched] == [f'p2test_stage_{JD}']


def test_start_queues_while_the_limit_is_full(manager, screens):
    manager.launch('stage', '2459860')  # staging = 1 (and it's listed after JD, as it isn't in nights.txt)
    drive(manager, 's')
    assert [name for name, _, _ in screens.launched] == ['p2test_stage_2459860']
    assert manager.night(JD).state.label == 'queued to stage'
    drive(manager, 's')  # takes it back
    assert manager.night(JD).state.label == 'queued'


def test_run_asks_for_the_job_cap(manager, screens):
    finish(manager.config.state_dir(JD), 'stage', 'build')
    manager.hold(JD)  # or the TUI would start it itself, with the config's cap
    drive(manager, 's', ['5', '0'], 'enter')  # the default (200) is selected, so typing replaces it
    (name, _, env), = screens.launched
    assert name == f'p2test_run_{JD}' and env['MAX_JOBS'] == '50'


def test_build_asks_for_the_runs_job_cap(manager, screens):
    finish(manager.config.state_dir(JD), 'stage')
    manager.hold(JD)  # or the TUI would start it itself
    drive(manager, 's', ['5', '0'], 'enter')
    (name, _, env), = screens.launched
    assert name == f'p2test_build_{JD}' and 'MAX_JOBS' not in env
    assert manager.job_cap(JD, 'run') == 50


def test_approve_writes_the_marker_with_a_note(manager):
    finish(manager.config.state_dir(JD), 'stage', 'build', 'run')
    drive(manager, 'y', list('looks good'), 'enter')
    assert 'looks good' in (manager.config.state_dir(JD) / 'approved').read_text()


def test_approve_can_be_cancelled(manager):
    finish(manager.config.state_dir(JD), 'stage', 'build', 'run')
    drive(manager, 'y', 'escape')
    assert not (manager.config.state_dir(JD) / 'approved').exists()


def test_hold_and_release(manager):
    drive(manager, 'h', 'enter')
    assert (manager.config.state_dir(JD) / 'hold').exists()
    drive(manager, 'h')
    assert not (manager.config.state_dir(JD) / 'hold').exists()


def test_reset_removes_markers(manager):
    state_dir = manager.config.state_dir(JD)
    finish(state_dir, 'stage', 'build', 'run')
    (state_dir / 'approved').write_text('yes\n')
    manager.hold(JD)  # or the TUI would start pruning it

    async def go():  # with the keys alone, as inside screen; the buttons are four to a row, and cancel last
        app = ManagerApp(manager)
        focused = []
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            await pilot.press('R')
            await settle(app, pilot)
            focused.append(app.focused.id)
            for key in ('left', 'up', 'left', 'right', 'down', 'down', 'up'):
                await pilot.press(key)
                focused.append(app.focused.id)
            await pilot.press('enter')
            await settle(app, pilot)
        return [name.removeprefix('choice_') for name in focused]
    assert asyncio.run(go()) == ['cancel', 'archive', 'stage', 'cancel', 'stage', 'archive', 'cancel', 'build']
    assert sorted(p.name for p in state_dir.iterdir()) == ['hold', 'stage.exit', 'stage.started']


def test_adding_a_note(manager):
    drive(manager, 'c', list('bad RFI'), 'enter')
    assert manager.night(JD).markers.latest_note() == 'bad RFI'
    drive(manager, 'c', 'enter')  # an empty note adds nothing
    assert len(manager.night(JD).markers.notes) == 1


def test_adding_nights(manager):
    drive(manager, 'n', list('2459862 2459863'), 'enter')
    assert m.read_queue(manager.config.nights_file) == [JD, '2459862', '2459863']


def test_auto_mode_launches_from_the_tui(manager, screens):
    manager.auto = True
    drive(manager)
    assert [name for name, _, _ in screens.launched] == [f'p2test_stage_{JD}']


def test_the_selection_survives_a_refresh(manager):
    m.add_to_queue(manager.config.nights_file, ['2459862', '2459863'])

    async def go():
        app = ManagerApp(manager)
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            await pilot.press('down', 'down')
            await settle(app, pilot)
            app.poll()
            await settle(app, pilot)
            return app.selected_jd()
    assert asyncio.run(go()) == '2459863'


def test_abort_needs_its_button_not_just_enter(manager, screens):
    manager.launch('stage', JD)
    drive(manager, 'x', 'enter')  # the dialog starts on cancel
    assert screens.interrupted == []

    async def go():
        app = ManagerApp(manager)
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            await pilot.press('x')
            await settle(app, pilot)
            await pilot.click('#choice_abort')
            await settle(app, pilot)
    asyncio.run(go())
    assert screens.interrupted == [f'p2test_stage_{JD}']


def test_dialogs_fit(manager):
    """A long question wraps, and every button shows (even with many steps), instead of running off the dialog."""
    finish(manager.config.state_dir(JD), 'stage', 'build', 'run')

    async def go():
        app = ManagerApp(manager)
        async with app.run_test(size=(110, 30)) as pilot:
            await settle(app, pilot)
            for key in ('y', 'R'):  # approve's question is long; reset has a button for every step
                await pilot.press(key)
                await settle(app, pilot)
                inside = app.screen.query_one('#dialog').content_region
                for widget in app.screen.query('Label, Button'):
                    assert widget.size.width <= inside.width and inside.contains_region(widget.region), (key, widget)
                await pilot.press('escape')
                await settle(app, pilot)
    asyncio.run(go())


def test_status_is_the_saved_report_once_pruned(manager, monkeypatch):
    shown = []
    monkeypatch.setattr(ManagerApp, 'run_suspended', lambda app, command, hint='': shown.append(command))
    finish(manager.config.state_dir(JD), 'stage', 'build', 'run')
    drive(manager, 'p')
    assert 'pipeline_status.py' in shown[-1][-1]  # the makeflow folder still has its logs, for hera_opm to read

    report = manager.config.makeflow_dir(JD) / f'pipeline_status_report_{JD}.txt'  # as prune saves it
    report.parent.mkdir(parents=True)
    report.write_text('the report\n')
    drive(manager, 'p')
    assert shown[-1][-1] == str(report)

    cold = Path(manager.config.cold_root) / f'{JD}_analysis' / 'makeflow' / report.name  # as archive copies it
    cold.parent.mkdir(parents=True)
    report.rename(cold)
    drive(manager, 'p')
    assert shown[-1][-1] == str(cold)


def test_the_free_space_shown(manager):
    async def status_line():
        app = ManagerApp(manager)
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            return str(app.query_one('#status').content)

    Path(manager.config.nights_root).mkdir(parents=True)
    status = asyncio.run(status_line())
    assert re.search(r'\d TB free', status) and 'cold storage' not in status  # cold_root isn't there until archive
    Path(manager.config.cold_root).mkdir(parents=True)
    assert re.search(r'\d TB free   cold storage \d+\.\d TB free', asyncio.run(status_line()))


def test_what_holds_new_nights_back(manager):
    manager.config.min_free_tb = 1e9
    Path(manager.config.nights_root).mkdir(parents=True)

    async def go():
        app = ManagerApp(manager)
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            return str(app.query_one('#status').content), str(app.query_one('#detail').content)

    status, detail = asyncio.run(go())  # auto is off, so JD isn't held back by the disk, as it wouldn't start anyway
    assert 'TB free (min 1e+09)' in status and 'NEW NIGHTS WAIT' not in status and 'waiting for room' not in detail
    manager.auto = True
    status, detail = asyncio.run(go())
    assert 'NEW NIGHTS WAIT: ' in status and 'min_free_tb = 1e+09' in status
    assert 'waiting for room to stage: ' in detail and 'min_free_tb = 1e+09' in detail


def test_the_order_of_states(manager):
    S = m.NightState
    states = [S('2459870', 'stage', 'waiting', label='queued'),
              S('2459861', 'stage', 'waiting', label='queued to stage', requested=True),
              S('2459869', 'archive', 'done', label='done'),
              S('2459864', 'run', 'active', label='running'),
              S('2459868', 'run', 'review', label='review'),
              S('2459863', 'run', 'failed', label='run failed'),
              S('2459860', 'stage', 'waiting', label='queued'),
              S('2459862', 'run', 'active', label='running'),
              S('2459866', 'prune', 'waiting', label='approved'),
              S('2459865', 'build', 'waiting', True, label='staged (held)'),
              S('2459872', 'build', 'waiting', label='staged'),
              S('2459858', 'stage', 'waiting', True, label='queued (held)'),
              S('2459871', 'stage', 'active', label='staging'),
              S('2459859', 'run', 'failed', label='queued to run again', requested=True)]
    assert [f'{s.label} {s.jd}' for s in sorted(states, key=lambda s: state_order(s, manager.config))] == [
        'staging 2459871', 'staged 2459872', 'staged (held) 2459865', 'running 2459862', 'running 2459864',
        'run failed 2459863', 'queued to run again 2459859', 'review 2459868', 'approved 2459866', 'done 2459869',
        'queued to stage 2459861', 'queued 2459860', 'queued 2459870', 'queued (held) 2459858']


def test_sorting_by_state(manager):
    m.add_to_queue(manager.config.nights_file, ['2459862'])
    finish(manager.config.state_dir('2459862'), 'stage')
    manager.hold('2459862')  # staged (held), so it stays where it is

    async def go():
        app = ManagerApp(manager)
        async with app.run_test(size=(160, 40)) as pilot:
            await settle(app, pilot)
            shown = []
            for _ in range(3):  # the queue's order, then by state, then back
                header = str(app.query_one('#nights').columns[app.state_column].label)
                shown.append(([night.jd for night in app.nights], app.selected_jd(), header))
                await pilot.press('o')
                await settle(app, pilot)
            return shown

    assert asyncio.run(go()) == [([JD, '2459862'], JD, 'state'), (['2459862', JD], JD, 'state ▼'),
                                 ([JD, '2459862'], JD, 'state')]  # the cursor stays on the same night
