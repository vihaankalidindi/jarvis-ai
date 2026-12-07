ObjC.import('AppKit');
ObjC.import('Foundation');

const state = {
    resources: '', support: '', session: '', activeLog: 'setup.log',
    setup: null, voice: null, test: null, stopping: false, lastLog: '', spinning: false,
};
const ui = {};
const files = $.NSFileManager.defaultManager;

function running(task) {
    return Boolean(task && task.isRunning);
}

function terminate(task) {
    if (running(task)) task.terminate;
}

function read(path) {
    const content = $.NSString.stringWithContentsOfFileEncodingError(path, $.NSUTF8StringEncoding, null);
    if (!content || content.isNil()) return '';
    return ObjC.unwrap(content);
}

function writeableLog(name) {
    const path = state.session + '/' + name;
    if (!files.createFileAtPathContentsAttributes(path, $.NSData.data, $({NSFilePosixPermissions: 384}))) {
        throw new Error('Could not create the local activity log.');
    }
    return $.NSFileHandle.fileHandleForWritingAtPath(path);
}

function launch(operation, log) {
    const handle = writeableLog(log);
    const task = $.NSTask.alloc.init;
    task.setExecutableURL($.NSURL.fileURLWithPath('/bin/bash'));
    task.setArguments($([state.resources + '/bootstrap.sh', state.support, state.session, operation]));
    task.setStandardOutput(handle);
    task.setStandardError(handle);
    const launched = task.launchAndReturnError(null);
    handle.closeFile;
    if (!launched) throw new Error('Jarvis could not start its local setup process.');
    state.activeLog = log;
    return task;
}

function setProgress(active) {
    if (active === state.spinning) return;
    state.spinning = active;
    if (active) ui.progress.startAnimation(null);
    else ui.progress.stopAnimation(null);
    ui.progress.setHidden(!active);
}

function refresh() {
    if (!state.session) return;
    const active = running(state.setup);
    const port = read(state.session + '/ready').trim();
    const ready = active && /^\d+$/.test(port) && !state.stopping;
    const listening = running(state.voice);
    const testing = running(state.test);
    const status = read(state.session + '/status').trim();
    let description = status || 'Starting setup';
    if (ready && listening) description = 'Microphone on. Say “Jarvis, say hello” and pause.';
    else if (ready && testing) description = 'Waiting for a reply from the local model';
    else if (active && state.stopping) description = 'Stopping Jarvis';
    else if (!active && !state.stopping && state.setup && state.setup.terminationStatus !== 0) {
        description = 'Setup stopped. Review the activity and try again.';
    }
    ui.status.setStringValue(description);
    ui.start.setEnabled(!active);
    ui.stop.setEnabled(active && !state.stopping);
    ui.listen.setEnabled(ready && !testing);
    ui.listen.setTitle(listening ? 'Stop Listening' : 'Start Listening');
    ui.test.setEnabled(ready && !listening && !testing);
    ui.open.setEnabled(ready);
    ui.key.setEnabled(Boolean(read(state.session + '/authenticator-key').trim()));
    setProgress((active && !ready) || testing);

    let log = read(state.session + '/' + state.activeLog);
    if (!active && state.activeLog !== 'setup.log') log += '\n' + read(state.session + '/setup.log');
    log = log.replace(/\x1B\[[0-9;?]*[ -/]*[@-~]/g, '').replace(/\r\n?/g, '\n').slice(-12_000).trim();
    if (log !== state.lastLog) {
        state.lastLog = log;
        ui.activity.setString(log);
        ui.activity.scrollRangeToVisible($.NSMakeRange(log.length, 0));
    }
}

function start() {
    if (running(state.setup)) return;
    state.session = state.support + '/Runs/' + ObjC.unwrap($.NSUUID.UUID.UUIDString);
    if (!files.createDirectoryAtPathWithIntermediateDirectoriesAttributesError(
        state.session, true, $({NSFilePosixPermissions: 448}), null,
    )) throw new Error('Could not create your Jarvis folder in Application Support.');
    state.stopping = false;
    state.voice = null;
    state.test = null;
    state.lastLog = '';
    ui.activity.setString('');
    ui.logs.setEnabled(true);
    state.setup = launch('start', 'setup.log');
}

function stopAll() {
    state.stopping = true;
    terminate(state.voice);
    terminate(state.test);
    terminate(state.setup);
}

function action(handler) {
    return function () {
        try {
            handler();
            refresh();
        } catch (error) {
            ui.status.setStringValue(error.message || String(error));
        }
    };
}

ObjC.registerSubclass({
    name: 'JarvisSetupController',
    superclass: 'NSObject',
    protocols: ['NSApplicationDelegate'],
    methods: {
        'start:': {types: ['void', ['id']], implementation: action(start)},
        'stop:': {types: ['void', ['id']], implementation: action(stopAll)},
        'listen:': {types: ['void', ['id']], implementation: action(function () {
            if (running(state.voice)) terminate(state.voice);
            else state.voice = launch('listen', 'voice.log');
        })},
        'test:': {types: ['void', ['id']], implementation: action(function () {
            state.test = launch('test', 'test.log');
        })},
        'open:': {types: ['void', ['id']], implementation: action(function () {
            const port = read(state.session + '/ready').trim();
            if (!/^\d+$/.test(port)) throw new Error('Start Jarvis first.');
            $.NSWorkspace.sharedWorkspace.openURL($.NSURL.URLWithString('http://127.0.0.1:' + port));
        })},
        'key:': {types: ['void', ['id']], implementation: action(function () {
            const secret = read(state.session + '/authenticator-key').trim();
            if (!secret) throw new Error('A new setup key is available only after first enrollment.');
            const alert = $.NSAlert.alloc.init;
            alert.setMessageText('Jarvis sign-in key');
            alert.setInformativeText('Add this key to Apple Passwords or your authenticator, then use its six-digit code to sign in. Keep the key private.\n\n' + secret);
            alert.addButtonWithTitle('Done');
            alert.runModal;
        })},
        'knowledge:': {types: ['void', ['id']], implementation: action(function () {
            const panel = $.NSOpenPanel.openPanel;
            panel.setCanChooseDirectories(true);
            panel.setCanChooseFiles(false);
            panel.setAllowsMultipleSelection(false);
            panel.setMessage('Choose one folder Jarvis may read for local answers.');
            if (panel.runModal !== 1) return;
            const selected = ObjC.unwrap(panel.URL.path);
            if (!files.createDirectoryAtPathWithIntermediateDirectoriesAttributesError(
                state.support, true, $({NSFilePosixPermissions: 448}), null,
            )) throw new Error('Could not save the approved folder.');
            const target = state.support + '/knowledge-folder';
            if (!$.NSString.stringWithString(selected).writeToFileAtomicallyEncodingError(
                target, true, $.NSUTF8StringEncoding, null,
            )) throw new Error('Could not save the approved folder.');
            ui.status.setStringValue('Folder approved for reads. Restart Jarvis to apply.');
        })},
        'logs:': {types: ['void', ['id']], implementation: action(function () {
            $.NSWorkspace.sharedWorkspace.openURL($.NSURL.fileURLWithPath(state.session));
        })},
        'guide:': {types: ['void', ['id']], implementation: action(function () {
            const guide = $.NSURL.fileURLWithPath(state.resources + '/jarvis/README.md');
            $.NSWorkspace.sharedWorkspace.activateFileViewerSelectingURLs($([guide]));
        })},
        'tick:': {types: ['void', ['id']], implementation: function () {
            try { refresh(); } catch (error) { ui.status.setStringValue(String(error)); }
        }},
        'applicationShouldTerminateAfterLastWindowClosed:': {
            types: ['BOOL', ['id']], implementation: function () { return true; },
        },
        'applicationWillTerminate:': {types: ['void', ['id']], implementation: stopAll},
    },
});

function label(text, frame, size, secondary, strong) {
    const field = $.NSTextField.labelWithString(text);
    field.setFrame(frame);
    field.setFont($.NSFont.systemFontOfSizeWeight(size, strong ? $.NSFontWeightSemibold : $.NSFontWeightRegular));
    if (secondary) field.setTextColor($.NSColor.secondaryLabelColor);
    return field;
}

function button(title, frame, controller, selector) {
    const control = $.NSButton.buttonWithTitleTargetAction(title, controller, selector);
    control.setFrame(frame);
    control.setBezelStyle(1);
    return control;
}

function run(argv) {
    state.resources = argv[0];
    state.support = ObjC.unwrap($.NSHomeDirectory()) + '/Library/Application Support/Jarvis';
    const app = $.NSApplication.sharedApplication;
    const controller = $.JarvisSetupController.alloc.init;
    app.setDelegate(controller);
    app.setActivationPolicy(0);

    const window = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer($.NSMakeRect(0, 0, 656, 464), 7, 2, false);
    window.setTitle('Jarvis Setup');
    window.setReleasedWhenClosed(false);
    const content = window.contentView;

    content.addSubview(label('Set up Jarvis', $.NSMakeRect(24, 401, 608, 34), 28, false, true));
    content.addSubview(label('Install the complete local assistant, private workspace, and voice.', $.NSMakeRect(25, 372, 607, 22), 14, true, false));
    content.addSubview(label('The first setup can download about 6 GB.', $.NSMakeRect(25, 349, 607, 20), 13, true, false));
    ui.start = button('Set Up & Start', $.NSMakeRect(23, 298, 151, 32), controller, 'start:');
    ui.start.setKeyEquivalent('\r');
    ui.stop = button('Stop Jarvis', $.NSMakeRect(179, 298, 111, 32), controller, 'stop:');
    ui.listen = button('Start Listening', $.NSMakeRect(340, 298, 151, 32), controller, 'listen:');
    ui.test = button('Test Text Reply', $.NSMakeRect(496, 298, 137, 32), controller, 'test:');
    [ui.stop, ui.listen, ui.test].forEach(control => control.setEnabled(false));
    [ui.start, ui.stop, ui.listen, ui.test].forEach(control => content.addSubview(control));

    ui.open = button('Open Jarvis', $.NSMakeRect(23, 267, 151, 30), controller, 'open:');
    ui.key = button('Show Login Key', $.NSMakeRect(179, 267, 151, 30), controller, 'key:');
    [ui.open, ui.key].forEach(control => { control.setEnabled(false); content.addSubview(control); });

    ui.status = label('Ready to set up', $.NSMakeRect(25, 238, 605, 24), 14, false, true);
    content.addSubview(ui.status);
    ui.progress = $.NSProgressIndicator.alloc.initWithFrame($.NSMakeRect(25, 222, 606, 12));
    ui.progress.setIndeterminate(true);
    ui.progress.setHidden(true);
    content.addSubview(ui.progress);

    const scroll = $.NSScrollView.alloc.initWithFrame($.NSMakeRect(25, 62, 606, 149));
    scroll.setHasVerticalScroller(true);
    scroll.setBorderType(1);
    ui.activity = $.NSTextView.alloc.initWithFrame($.NSMakeRect(0, 0, 600, 158));
    ui.activity.setEditable(false);
    ui.activity.setVerticallyResizable(true);
    ui.activity.setHorizontallyResizable(false);
    ui.activity.setAutoresizingMask(2);
    ui.activity.textContainer.setWidthTracksTextView(true);
    ui.activity.setTextContainerInset($.NSMakeSize(10, 8));
    ui.activity.setFont($.NSFont.monospacedSystemFontOfSizeWeight(12, $.NSFontWeightRegular));
    scroll.setDocumentView(ui.activity);
    content.addSubview(scroll);

    ui.logs = button('Open Logs', $.NSMakeRect(23, 16, 111, 30), controller, 'logs:');
    ui.logs.setEnabled(false);
    content.addSubview(ui.logs);
    content.addSubview(button('Setup Guide', $.NSMakeRect(139, 16, 111, 30), controller, 'guide:'));
    content.addSubview(button('Choose Knowledge Folder', $.NSMakeRect(255, 16, 186, 30), controller, 'knowledge:'));

    const timer = $.NSTimer.scheduledTimerWithTimeIntervalTargetSelectorUserInfoRepeats(.6, controller, 'tick:', null, true);
    window.center;
    window.makeKeyAndOrderFront(null);
    app.activateIgnoringOtherApps(true);
    app.run;
    timer.invalidate;
}
