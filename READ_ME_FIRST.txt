AETHEXFLOW STUDIO — NATIVE DESKTOP
================================
1. Extract the entire ZIP to a new folder.
2. Double-click AethexFlow Studio.pyw.
   This is the direct desktop launcher, NOT a build.cmd. It does not
   launch the prior HTML/browser UI.
3. First launch automatically installs missing native Qt WebEngine
   components into your selected Python environment. The setup window
   displays the actual progress. Python 3.10+ is required.
4. Select your local llama-server executable and GGUF model in Settings
   once. The local runtime auto-starts on subsequent launches, and the
   settings, chats, project records and workflow revisions persist locally.
   An existing valid configuration is reused.
5. Open a project folder or import a ZIP. Use native tabs for AI Assistant,
   Workflow, Visual Editor, Source & Packets, Research and Build & Audit.
6. Existing local static HTML selection writes actual source bytes. The
   visual editor includes text/CSS/attributes, insert, duplicate, remove
   and sibling reorder. Dynamic JSX source mapping requires Babel/PostCSS
   (automatically prepared when npm is installed). Literal framework
   templates and static HTML may be edited without that adapter.
7. Native DAG uses actual QGraphicsScene nodes and ports, not an embedded
   browser workflow. Select output then input to connect. Select a node
   to configure, drag to arrange, Run or Export build.
8. New static website pages can be generated from native layout choices
   and edited in the visual preview. Local dev server preview supports
   local HTTP; unsupported dynamic mappings can use the source editor.
9. AI jobs and project tools run with current local OS permissions.
   Workspace file operations are path confined, but project commands are
   NOT an actual OS security sandbox. For untrusted code use an external
   VM/Windows Sandbox environment.

No build.cmd, old app.html, browser fallback, or separate DAG application
is included in this distribution. Core Python modules and uploaded
packet protocol are retained.

VERIFIED HERE
- Backend integration: source modification, packet round trips, project
  registration, preview server, DAG and independent workflow export, real
  Python command execution, failure reporting, verification and rollback.
- Runtime lifecycle with mock llama-server process: startup, streaming
  transport and crash recovery.
- Python syntax and embedded JS syntax checks.
Native Qt/Windows visual rendering and real GGUF inference were not
verified in the Linux build environment because Qt and a GGUF model
were unavailable. This is a direct native Python application package,
not a precompiled Windows EXE.

If native startup fails, the launcher opens a setup/error window and
records actual errors in:
%USERPROFILE%\.aethexflow_forge\native-launch.log
The installed native desktop is launched directly after successful setup.

UI ATTACHER
Open the UI Attacher tab. Drag a block or DAG node into the page,
edit HTML/CSS/JavaScript or inspect an element visually, save reusable
blocks locally, and generate or modify a block with your configured GGUF.
Create controls for entire DAG creates bound inputs/results, Run and status.
Export UI + DAG creates an independent build.py package; run it for live
workflow execution. Attach to HTML embeds the static UI with rollback;
it does not automatically integrate every framework's backend.


INSTALLER OPTION
The successful release artifact also contains a standalone build.py.
Open it to unpack the entire source, install missing dependencies,
reuse selected local model/runtime, and launch the native application.
After installation use the AethexFlow Studio.pyw launcher in the chosen
installation folder. An internet connection is needed for missing
addons, not for ordinary local workspace use.

UPDATE YOUR EXISTING STUDIO: close it and open the new standalone build.py.
Existing settings, projects, chats, workflows, and saved visual blocks remain.
ZIPs extract into managed projects automatically. The default assistant mode
is Auto. Say or type "setup environment" to prepare real project dependencies;
routine controls do not wait for GGUF. Complex code changes use GGUF with tools.
Press Enter to send (Shift+Enter for newline). Mic is push-to-talk; local speech
model weights download on first use. Activity log is collapsible.
