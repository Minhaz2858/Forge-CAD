# Autodesk Fusion API --- Object Model Reference

**Purpose:** Standalone Markdown reference for Forge CAD engineers and
AI coding agents.\
**Primary source:** User-supplied `Fusion.pdf`, titled *Autodesk Fusion
360 API Object Model*.\
**Supplementary source:** Autodesk Platform Services Fusion API overview
and Autodesk's current Fusion API documentation.\
**Prepared:** 2026-12-07

> **Source warning:** The supplied object-model diagram is dated
> **September 21, 2017**. It is useful for understanding the breadth and
> conceptual grouping of the Fusion API, but it is not a current API
> specification. Use Autodesk's current API Reference Manual for exact
> classes, methods, properties, events, enums, signatures, argument
> types and return values.

------------------------------------------------------------------------

## 1. Official Autodesk Fusion API entry point

Autodesk describes the Fusion API as a way to create scripts, add-ins
and applications that extend Fusion, automate tasks, introduce features
and integrate Fusion with external systems.

-   [Autodesk Platform Services --- Autodesk Fusion API
    overview](https://aps.autodesk.com/developer/overview/autodesk-fusion-api)
-   [Welcome to the Fusion
    API](https://help.autodesk.com/view/fusion360/ENU/?guid=GUID-A92A4B10-3781-4925-94C6-47DA85A4F65A)
-   [Fusion API User's
    Manual](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/UserManualIndex_UM.htm)
-   [Fusion API Reference
    Manual](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/ReferenceManual_UM.htm)
-   [Fusion API
    Samples](https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/SampleList.htm)

Autodesk's welcome page organizes the API help into three major
resources:

1.  **User's Manual** --- high-level concepts and explanations; the
    recommended starting point.
2.  **Reference Manual** --- detailed information about API objects,
    methods, properties, events and enums; the primary authority during
    implementation.
3.  **Code Samples** --- runnable examples demonstrating API calls and
    common workflows.

The current sample catalogue covers modeling, sketches, features, B-Rep
and geometry, assemblies, joints, materials and appearances, UI,
drawings, CAM and electronics.

### Rule for coding agents

For every Fusion API call used in production:

1.  Find the exact member in the current Reference Manual.
2.  Confirm availability in the supported Fusion version and active
    design context.
3.  Check inputs, units, return values, failure behavior and object
    lifetime.
4.  Inspect a current Autodesk sample where one exists.
5.  Add an integration test in a real Fusion session.
6.  Never infer a method signature from a class name in the 2017
    diagram.

------------------------------------------------------------------------

## 2. What the supplied PDF contains

The supplied PDF is a one-page visual map titled **Autodesk Fusion 360
API Object Model**. Its footer is dated September 21, 2017.

The diagram groups API types and relationships into broad areas:

-   Application, documents, products and data management.
-   User interface, commands, controls, events, workspaces and palettes.
-   Design, components, occurrences and bodies.
-   Sketches, profiles, dimensions and geometric constraints.
-   Construction geometry: planes, axes and points.
-   Feature collections and feature input definitions.
-   B-Rep topology: bodies, lumps, shells, faces, loops, edges, co-edges
    and vertices.
-   Assembly objects, joints, joint origins, joint motion and rigid
    groups.
-   Mesh bodies and triangle meshes.
-   CAM folders, setups, operations, patterns and toolpaths.
-   Import/export options, materials, appearances and physical
    properties.
-   Custom graphics, 2D/3D geometry and math utilities.

The PDF uses colored groupings and a legend to distinguish object
categories. The text extraction below cannot preserve the spatial
layout, inheritance arrows or all visual relationships. Consult the
original PDF page for that visual arrangement.

### 2.1 Major object families and relevance to Forge CAD

  -----------------------------------------------------------------------
  Object family           Representative types    Forge CAD relevance
                          visible in the PDF      
  ----------------------- ----------------------- -----------------------
  Application and UI      `Application`,          Connect to the running
                          `UserInterface`,        Fusion session and
                          `ViewPort`, `Camera`,   provide a native add-in
                          commands, toolbars,     command/palette if
                          palettes, events        needed

  Documents and data      `Documents`,            Identify the active
                          `Document`,             document and manage
                          `FusionDocument`,       project/document
                          `DataProject`,          context
                          `DataFolder`,           
                          `DataFile`, `DataHub`   

  Design structure        `Product`, `Design`,    Model assemblies as
                          `Component`,            component definitions
                          `Occurrence`,           and placed instances,
                          `OccurrenceList`        not flat solid lists

  B-Rep topology          `BRepBody`, `BRepLump`, Inspect geometry,
                          `BRepShell`,            identify faces/edges,
                          `BRepFace`, `BRepLoop`, reason about topology
                          `BRepEdge`,             and validate results
                          `BRepCoEdge`,           
                          `BRepVertex`            

  Sketches                `Sketch`, `SketchLine`, Build constrained 2D
                          `SketchArc`,            geometry as the basis
                          `SketchCircle`,         for parametric features
                          `SketchEllipse`,        
                          `SketchFittedSpline`,   
                          `SketchPoint`           

  Sketch constraints      Coincident, collinear,  Translate design intent
                          concentric, midpoint,   into explicit geometric
                          parallel,               relationships
                          perpendicular,          
                          horizontal, vertical,   
                          tangent, smooth, equal  
                          and symmetry            
                          constraints             

  Sketch dimensions       Linear, angular,        Keep dimensions
                          diameter, radial and    editable and explicit
                          ellipse dimensions      

  Construction geometry   `ConstructionPlane`,    Define stable
                          `ConstructionAxis`,     references for complex
                          `ConstructionPoint`     part and assembly
                                                  operations

  Modeling features       Extrude, revolve, hole, Prefer native
                          fillet, chamfer, shell, parametric features and
                          loft, sweep, coil, rib, preserve editable
                          pipe, patch, thicken,   design history
                          offset, draft, split,   
                          stitch and more         

  Patterns/transforms     Circular, rectangular   Build repeatable and
                          and path patterns;      maintainable geometry
                          mirror, move and scale  

  Assembly                `Joint`, `JointOrigin`, Define mechanical
                          `RigidGroup`,           relationships and
                          `AsBuiltJoint`, joint   degrees of freedom
                          motion types            

  Mesh                    `MeshBody`,             Handle mesh workflows
                          `MeshManager`,          separately from
                          `TriangleMesh`,         parametric B-Rep
                          `PolygonMesh`           workflows

  CAM                     CAM folders, setups,    Treat manufacturing
                          operations, patterns    setup and toolpaths as
                          and toolpath generation distinct from
                                                  design-model validity

  Materials and           `Material`,             Support mass, material
  properties              `Appearance`,           and appearance
                          `PhysicalProperties`,   workflows
                          `AreaProperties`        

  Import/export           `ImportManager`,        Support neutral-format
                          `ExportManager`,        exchange and downstream
                          STEP/IGES/SAT/STL and   workflows
                          Fusion archive options  

  Geometry/math           Curves, surfaces,       Support geometric
                          vectors, matrices,      analysis and robust
                          bounding boxes and      selection/measurement
                          evaluators              
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 3. Current Autodesk documentation: facts important to implementation

The following notes are based on Autodesk's linked documentation, not
inferred from the historical diagram.

### 3.1 Scripts versus persistent add-ins

Autodesk's *Creating a Script or Add-In* guide distinguishes the two
mainly by lifecycle:

-   A **script** runs when invoked and normally ends when its `run`
    function completes.
-   An **add-in** can load at Fusion startup, remain active during the
    Fusion session, add commands/UI, and stop when unloaded or Fusion
    closes.
-   An add-in has `run(context)` and `stop(context)` entry points.
    `stop` is the place to clean up UI elements and resources.
-   Its JSON manifest contains metadata such as product, type, ID,
    version, startup behavior and supported operating systems.

**Forge CAD recommendation:** use a persistent Fusion add-in as the
desktop-side connector. A script is useful for prototypes and isolated
tests, but not as the primary lifecycle for a continuously available
conversational CAD agent.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/WritingDebugging_UM.htm>

### 3.2 Python add-in template and palette UI

Autodesk's Python add-in template demonstrates command dialogs, an
HTML-based palette, and communication between the palette's
HTML/JavaScript and the add-in. It also provides a reusable folder
structure and event helper libraries.

**Forge CAD implication:** a Fusion palette can provide a native
bridge/status panel. The main Forge CAD conversational experience can
remain in the Forge application; the whole web app does not need to be
embedded in Fusion.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/PythonTemplate_UM.htm>

### 3.3 Documents, products, components and occurrences

Autodesk documents that:

-   A document can contain different Products, such as design data and
    CAM data.
-   A Design is a Product type.
-   A design contains components; the root component is the top-level
    component.
-   Components contain geometry such as bodies, sketches and
    construction geometry.
-   An occurrence is an instance/reference of a component, not an
    independent duplicate of its geometry.
-   Multiple occurrences can reference the same component definition.
-   When using the API, new geometry is created in the component through
    which the API is accessed. Do not assume the UI's active component
    controls API creation.

**Forge CAD requirement:** every CAD command must identify the target
document, design, component/occurrence and coordinate context
explicitly.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/ComponentsProxies_UM.htm>

### 3.4 B-Rep topology

Autodesk's B-Rep guide explains:

-   `BRepBody` is accessed through a component's body collection.
-   A body contains lumps; Fusion enforces one lump per body.
-   A lump can contain shells.
-   A shell is a connected set of faces and can represent the outside or
    an internal void.
-   A face is a surface within a body.
-   A loop defines a boundary of a face.
-   An edge is a curve shared by adjacent faces.
-   A vertex is an endpoint of an edge.
-   A co-edge is face-specific and has an ordered orientation around a
    face boundary.

**Forge CAD requirement:** build geometry inspection around semantic
geometry and stable references where available. Treat raw face/edge
indices as volatile across feature recomputes.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/BRepGeometry_UM.htm>

### 3.5 Units

Autodesk's units guide states that common internal Fusion design API
units include:

-   Length: centimeters.
-   Angle: radians.
-   Mass: kilograms.

The guide separately lists CAM units, including length in centimeters
and angle in degrees, plus manufacturing-specific units for velocity,
time, power, flow, area, volume and temperature.

User-entered expressions can be values in the active unit, explicit
units such as `3 in`, fractions such as `3/2`, or parameter expressions.
Autodesk recommends using `UnitsManager` utilities to validate and
evaluate expressions.

**Forge CAD requirement:** maintain typed quantities with explicit units
in the agent's engineering specification. Convert at the connector
boundary. Never pass raw millimeter values directly into an API call
that expects centimeters, or assume every angle API uses degrees.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Units_UM.htm>

### 3.6 Threading and custom events

Autodesk's threading guide describes a pattern where network requests or
file polling can happen on a worker thread, then data is sent back to
the add-in's main thread through a custom event.

The guide explicitly warns that Fusion API functions must not be called
from the worker thread; Fusion-specific work must be performed by the
add-in on the main thread. It also advises terminating an active command
before event-triggered model changes where appropriate.

**Forge CAD requirement:**

-   LLM requests, retrieval, network I/O and non-Fusion computation may
    run outside the Fusion API thread.
-   The connector must marshal CAD read/write commands to the Fusion
    main thread.
-   Worker threads must never directly mutate Fusion geometry or call
    Fusion API methods.
-   Use a queued command/event boundary with cancellation and timeout
    behavior.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Threading_UM.htm>

### 3.7 Design types and design intent

Autodesk's design-intent documentation describes hybrid, part and
assembly design types and notes that behavior differs by design type.
For example, part designs do not support some assembly-specific
operations, and assembly designs do not support part feature creation in
the same way.

**Forge CAD requirement:** inspect the active design type before
planning operations. Reject or re-plan unsupported commands rather than
attempting them blindly.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/DesignIntent_UM.htm>

### 3.8 Official sample catalogue

Autodesk's current sample list includes examples for component
traversal, construction geometry, sketches, constraints, extrude,
revolve, hole, fillet, chamfer, shell, loft, sweep, patterns, mirror,
split, B-Rep queries, physical properties, interference analysis,
assembly traversal, joints, import/export, parameters, drawings, UI
commands, palettes, CAM setup and toolpath generation.

Source:
<https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/SampleList.htm>

------------------------------------------------------------------------

## 4. Recommended Forge CAD desktop integration pattern

This is an implementation recommendation derived from Autodesk's
documentation and Forge CAD's desktop-execution requirement.

``` text
Forge CAD Web/Desktop UI
        |
        | User request, design intent, approvals
        v
Forge Backend / Agent Orchestrator
        |
        | Typed CAD command plan
        v
Forge Desktop Bridge
        |
        | Authenticated local IPC / command queue
        v
Fusion Persistent Add-In
        |
        | Main-thread event/command dispatch
        v
Fusion API
        |
        | Native parametric features and assembly objects
        v
Active Fusion Document / Design
        |
        | Recompute, read-back, geometry checks, save state
        v
Verification Result + Evidence
        |
        v
Forge UI / Agent Conversation
```

### 4.1 Layer responsibilities

  -----------------------------------------------------------------------
  Layer                               Responsibility
  ----------------------------------- -----------------------------------
  Forge UI                            Projects, conversations, design
                                      review, approvals, model
                                      visualization and status

  Agent orchestrator                  Interpret intent, ask clarifying
                                      questions, plan, call tools, manage
                                      state and approvals

  CAD command schema                  Typed, validated and versioned
                                      commands; no arbitrary generated
                                      Python execution

  Desktop bridge                      Authenticated local transport,
                                      process/session discovery,
                                      queueing, timeouts and health

  Fusion add-in                       Read active context, execute
                                      approved commands on the Fusion
                                      main thread, return structured
                                      results

  CAD verification                    Re-read model state, inspect
                                      feature status, topology and
                                      engineering checks

  Audit/revision layer                Record user intent, plan, approval,
                                      command, result, evidence and
                                      revision
  -----------------------------------------------------------------------

### 4.2 Command contract principles

Every command should include:

-   `command_id` and `plan_id`.
-   `document_id` and expected active-document identity.
-   Explicit target component/occurrence references.
-   Operation type and typed parameters.
-   Units and coordinate frame.
-   Preconditions and expected postconditions.
-   Approval state and risk classification.
-   Idempotency key and timeout.
-   Structured result with created entity references, warnings and
    errors.

Do not allow the LLM to send arbitrary source code to Fusion as the
normal execution path. The model should produce a constrained command
plan; a deterministic executor validates and dispatches it.

### 4.3 Safe execution loop

1.  Read the active Fusion document and design context.
2.  Confirm document identity, design type, component targets and units.
3.  Validate the typed command plan.
4.  Present a preview/diff and request approval when required.
5.  Execute on the Fusion main thread.
6.  Recompute and inspect the resulting feature/model state.
7.  Verify expected geometry and engineering constraints.
8.  Save a revision only after the requested verification gates pass.
9.  Return evidence, warnings and a traceable operation record.

------------------------------------------------------------------------

## 5. Limitations of the supplied PDF

-   It is dated 2017 and uses the historical name "Fusion 360" in its
    title.
-   It is a diagram, not a method-by-method reference.
-   It does not provide complete method signatures, parameters, return
    types, exception behavior or version availability.
-   Its visual relationships are not fully represented by text
    extraction.
-   Some extracted spellings may be OCR/transcription artifacts.
-   It must not be used as the sole source for implementation decisions.

------------------------------------------------------------------------

## 6. References and source provenance

All external references below are Autodesk sources. They were checked on
2026-12-07.

1.  Autodesk Platform Services --- Fusion API overview:
    <https://aps.autodesk.com/developer/overview/autodesk-fusion-api>
2.  Welcome to the Fusion API:
    <https://help.autodesk.com/view/fusion360/ENU/?guid=GUID-A92A4B10-3781-4925-94C6-47DA85A4F65A>
3.  Fusion API User's Manual:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/UserManualIndex_UM.htm>
4.  Fusion API Reference Manual:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/ReferenceManual_UM.htm>
5.  API Samples:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/SampleList.htm>
6.  Creating a Script or Add-In:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/WritingDebugging_UM.htm>
7.  Python Add-In Template:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/PythonTemplate_UM.htm>
8.  Documents, Products, Components, Occurrences, and Proxies:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/ComponentsProxies_UM.htm>
9.  Fusion Models (B-Rep and Geometry):
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/BRepGeometry_UM.htm>
10. Understanding Units in Fusion:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Units_UM.htm>
11. Working in a Separate Thread:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/Threading_UM.htm>
12. Programming for Design Intent:
    <https://help.autodesk.com/cloudhelp/ENU/Fusion-360-API/files/DesignIntent_UM.htm>

------------------------------------------------------------------------

## Appendix A --- Extracted text from the supplied PDF

The following is a raw text extraction from page 1 of the supplied PDF.
It is included for searchability and agent retrieval. It may not
preserve the visual grouping or spatial relationships of the original
diagram. Consult the original PDF page for exact visual context.

``` text
` 
Documents 
Application 
AUTODESK ®  Fusion  360  API Object Model 
Component 
BRepBody 
BRepShells 
BRepFaces 
BRepShell 
BRepFace 
BRepCoEdge 
BRepLoops 
BRepLoop 
BRepEdges 
BRepEdge 
MeshManager 
Features 
Feature  [ K ] 
ExtrudeFeatures 
RevolveFeatures 
ExtrudeFeature  ( K ) 
RevolveFeature  ( K ) 
Occurrences 
Occurrence 
OccurrenceList 
Component 
Sketches 
Sketch 
SketchCurve [ R ]  ( Q ) 
SketchLines 
SketchLine   ( R ) 
SketchArcs 
SketchArc   ( R ) 
SketchCircles 
SketchCircle   ( R ) 
SketchEllipses 
SketchEllipse   ( R ) 
SketchEllipticalArcs 
SketchEllipticalArc   ( R ) 
SketchFittedSplines 
SketchFittedSpline   ( R ) 
SketchDimensions 
SketchDimension  [ T ] 
SketchPoints 
SketchPoint  ( Q ) 
Profiles 
ProfileCurves 
ProfileCurve 
ConstructionPlanes 
ConstructionPlane 
ConstructionPoints 
ConstructionPoint 
ConstructionAxes 
ConstructionAxis 
Occurrence 
Design ( A ) 
BRepBodies 
ConstructionPlaneOffsetDefinition  ( D ) 
ConstructionPlaneAtAngleDefinition  ( D ) 
ConstructionPlaneDefinition  [ D ] 
Preferences 
GeneralPreferences 
MaterialPreferences 
GraphicsPreferences 
NetworkPreferences 
UnitAndValuePreferences 
BRepLumps 
BRepLump 
SketchCurves 
Profile 
ProfileLoops 
ProfileLoop 
ProductPreferencesCollection 
ProductPreferences  [ N ] 
DefaultUnitsPreferencesCollection 
DefaultUnitsPreferences  [ M ] 
Document  [ O ] FusionDocument  ( O ) 
BRepVertices 
BRepVertex 
CurveEvalutator 3 D 
SurfaceEvalutator 
CurveEvalutator 2 D 
BRepCoEdges 
Product  [ A ] 
ConstructionAxisDefinition  [ E ] 
ConstructionAxisByLineDefinition   ( E ) 
ConstructionAxisInput 
ConstructionPlaneByPlaneDefinition  ( D ) 
ConstructionPlaneInput 
ConstructionPointDefinition  [ F ] 
ConstructionPointInput 
ConstructionPointPointDefinition  ( F ) 
ConstructionPlaneTangentDefinition  ( D ) 
ConstructionPlaneMidplaneDefinition  ( D ) 
ConstructionPlaneTwoEdgesDefinition  ( D ) 
ConstructionPlaneThreePointsDefinition  ( D ) 
ConstructionPlaneTangentAtPointDefinition  ( D ) 
ConstructionPlaneDistanceOnPathDefinition  ( D ) 
ConstructionPointDefinition  ( F ) 
ConstructionAxisCircularFaceDefinition  ( E ) 
ConstructionAxisPerpendicularAtPointDefinition  ( E ) 
ConstructionAxisTwoPlaneDefinition  ( E ) 
ConstructionAxisTwoPointDefinition  ( E ) 
ConstructionAxisEdgeDefinition  ( E ) 
ConstructionAxisNormalToFaceAtPointDefinition  ( E ) 
ConstructionPointTwoEdgesDefinition  ( F ) 
ConstructionPointThreePlanesDefinition  ( F ) 
ConstructionPointEdgePlaneDefinition  ( F ) 
ConstructionPointCenterDefinition  ( F ) 
ExtrudeFeatureInput 
AngleExtentDefinition   ( L ) 
TwoSideAngleExtentDefinition   ( L ) 
ExtentDefinition  [ L ] 
OneSideToExtentDefinition  ( L ) 
TwoSideToExtentDefinition  ( L ) 
ExtentDefinition  [ L ] 
RevolveFeatureInput 
FusionDefaultUnitsPreferences  ( M ) 
FusionProductPreferences  ( N ) 
UserParameter  ( P ) 
Parameter [ P ] 
Products 
UserParameters 
ParameterList 
ModelParameters 
ModelParameter ( P ) 
GeometricConstraints 
GeometricConstraint  [ S ] 
SketchEntity  [ Q ] 
SketchFixedSplines 
SketchFixedSpline   ( R ) 
CoincidentConstraint  ( S ) 
CollinearConstraint  ( S ) 
ConcentricConstraint  ( S ) 
MidPointConstraint  ( S ) 
ParallelConstraint  ( S ) 
PerpendicularConstraint  ( S ) 
HorizontalConstraint  ( S ) 
HorizontalPointsConstraint  ( S ) 
VerticalConstraint  ( S ) 
VerticalPointsConstraint  ( S ) 
TangentConstraint  ( S ) 
SmoothConstraint  ( S ) 
EqualConstraint  ( S ) 
SymmetryConstraint  ( S ) 
CircularPatternConstraint  ( S ) 
RectangularPatternConstraint  ( S ) 
PolygonConstraint  ( S ) 
SketchLinearDimension  ( T ) 
SketchAngularDimension  ( T ) 
SketchDiameterDimension  ( T ) 
SketchRadialDimension  ( T ) 
SketchEllipseMajorRadiusDimension  ( T ) 
SketchConcentricCircleDimension  ( T ) 
SketchEllipseMinorRadiusDimension  ( T ) 
Selections 
BoolValueCommandInput  ( W ) 
ButtonControlDefinition   ( U ) 
CheckBoxControlDefinition   ( U ) 
Command 
CommandCreatedEvent 
CommandDefinition 
CommandDefintions 
UserInterface 
Workspaces 
FileDialog 
ToolbarPanelList 
ListControlDefinition   ( U ) 
CommandEvent 
CommandInputs 
ValidateInputsEvent 
CommandControl   ( V ) 
InputChangedEvent 
KeyboardEvent 
ListItems 
ListItem 
MeshBodies 
MeshBody 
MeshManager 
MouseEvent 
PolygonMesh 
TimelineGroups 
TimelineObject 
Timeline 
TimelineGroup 
ToolbarPanel 
ToolbarControls 
ToolbarControl  [ V ] 
Toolbars 
Toolbar 
TriangleMeshCalculator 
ValueCommandInput  ( W ) 
SelectionCommandInput  ( W ) 
CommandInput  [ W ] 
Workspace 
ToolbarPanels 
ControlDefinition  [ U ] 
SeperatorControl   ( V ) 
SplitButtonControl   ( V ) 
TriangleMesh 
TriangleMeshList 
TriangleMesh 
TriangleMesh 
HoleFeatures 
HoleFeature  ( K ) 
DistanceExtentDefinition  ( L ) 
HoleFeatureInput 
AllExtentDefinition  ( L ) 
OneSideToExtentDefinition  ( L ) 
ExtentDefinition  [ L ] 
MaterialLibraries 
MaterialLibrary 
Materials 
Appearances 
Material 
Appearance 
Properties 
Property 
Properties 
Property  [ CC ] 
CircularPatternFeatures 
CircularPatternFeature  ( K ) 
MirrorFeatures 
MirrorFeature  ( K ) 
PathPatternFeatures 
PathPatternFeature  ( K ) 
RectangularPatternFeatures 
RectangularPatternFeature  ( K ) 
ShellFeatures 
ShellFeature  ( K ) 
CircularPatternFeatureInput 
MirrorFeatureInput 
PathPatternFeatureInput 
RectangularPatternFeatureInput 
ShellFeatureInput 
ChamferFeatures 
ChamferFeature  ( K ) 
ChamferFeatureInput 
FilletFeatures 
FilletFeature  ( K ) 
FilletFeatureInput 
ChamferTypeDefinition  [ X ] 
DistanceAndAngleChamferTypeDefinition  ( X ) 
EqualDistanceChamferTypeDefinition  ( X ) 
TwoDistancesChamferTypeDefinition  ( X ) 
FilletEdgeSets 
FilletEdgeSet  [ Y ] 
ConstantRadiusFilletEdgeSet  ( Y ) 
Data 
DataFile 
DataFiles 
DataProject 
ListItems 
DraftFeatureInput 
DraftFeature  ( K ) 
DropDownCommandInput  ( W ) 
ExportManager 
ExportOptions  [ AA ] 
FusionArchiveExportOptions  ( AA ) 
IGESExportOptions   ( AA ) 
ListItem 
DraftFeatures 
MoveFeatureInput 
MoveFeature  ( K ) 
MoveFeatures 
MultiSelectCommandInput  ( W ) 
ReplaceFaceFeatureInput 
ReplaceFaceFeature  ( K ) 
ReplaceFaceFeatures 
SATExportOptions  ( AA ) 
IGESExportOptions  ( AA ) 
ScaleFeatureInput 
ScaleFeature  ( K ) 
ScaleFeatures 
SketchPointHolePositionDefinition   ( L ) 
SMTExportOptions  ( AA ) 
STEPExportOptions  ( AA ) 
STLExportOptions  ( AA ) 
ThreadFeatures 
ThreadFeatureInput 
ThreadFeature  ( K ) 
ThreadInfo 
SketchConicCurve 
SketchConicCurves 
SketchTextInput 
SketchText  ( Q ) 
SketchTexts 
DataProjects 
DataFolder 
DataFolders 
DataFolder 
WorkspaceEvent 
ExtendFeatures 
BoundaryFillFeature   ( K ) 
BoundaryFillFeatureInput 
BoundaryFillFeatures 
ButtonRowCommandInput   ( W ) 
ExtendFeature   ( K ) 
ExtendFeatureInput 
FloatSliderCommandInput   ( Z ) 
IntegerSliderCommandInput   ( Z ) 
SilhouetteSplit Features 
SilhouetteSplitFeature   ( K ) 
SilhouetteSplit FeatureInput 
SliderCommandInput  ( W )  [ Z ] 
SplitBodyFeatures 
SplitBody Feature  ( K ) 
SplitBody FeatureInput 
SplitFaceFeatures 
SplitFace Feature  ( K ) 
SplitFace FeatureInput 
StitchFeatures 
Stitch Feature  ( K ) 
Stitch FeatureInput 
TextBoxCommandInput   ( W ) 
ThickenFeatures 
Thicken Feature  ( K ) 
ThickenFeatureInput 
OffsetFeatures 
OffsetFeature   ( K ) 
OffsetFeatureInput 
BRepCell 
BRepCells 
SketchEntityList 
BallJointMotion  ( BB ) 
CylindricalJointMotion  ( BB ) 
FloatSpinnerCommandInput  ( W ) 
GroupCommandInput  ( W ) 
ImageCommandInput  ( W ) 
IntegerSpinnerCommandInput  ( W ) 
Joint 
JointGeometry 
JointLimits 
JointMotion  [ BB ] 
Joints 
PinSlotJointMotion  ( BB ) 
PlanarJointMotion  ( BB ) RadioButtonCommandInput  ( W ) 
RevoluteJointMotion  ( BB ) 
RigidJointMotion  ( BB ) 
SliderJointMotion  ( BB ) 
TabCommandInput  ( W ) 
TrimFeature  ( K ) 
TrimFeatureInput 
TrimFeatures 
UnstitchFeature  ( K ) 
UnstitchFeatures 
JointLimits 
JointLimits 
JointLimits 
JointLimits 
JointLimits 
2 D Geometry 
Arc 2 D  ( G ) 
Circle 2 D   ( G ) 
Ellipse 2 D   ( G ) 
EllipticalArc 2 D   ( G ) 
Line 2 D   ( G ) 
NurbsCurve 2 D   ( G ) 
Point 2 D 
CurveEvaluator 2 D 
Curve 2 D  [ G ] 
CurveEvaluator 2 D 
3 D Math 
Vector 3 D 
Matrix 3 D 
BoundingBox 3 D 
2 D Math 
Vector 2 D 
Matrix 2 D 
BoundingBox 2 D 
BaseFeature   ( K ) 
BaseFeatures 
BoxFeature   ( K ) 
BoxFeatures 
CylinderFeature   ( K ) 
CylinderFeatures 
FormFeature   ( K ) 
FormFeatures 
PatchFeature   ( K ) 
PatchFeatures 
PipeFeature   ( K ) 
PipeFeatures 
RemoveFeature   ( K ) 
RemoveFeatures 
ReverseNormalFeature   ( K ) 
ReverseNormalFeatures 
RibFeature   ( K ) 
RibFeatures 
RuleFilletFeature   ( K ) 
RuleFilletFeatures 
SphereFeature   ( K ) 
SphereFeatures 
TorusFeature   ( K ) 
TorusFeatures 
WebFeature   ( K ) 
WebFeatures 
AsBuiltJoint 
AsBuiltJointInput 
AsBuiltJonts 
FusionArchiveImportOptions   ( CC ) 
IGESImportOptions   ( CC ) 
ImportManager 
ImportOptions  [ CC ] 
JointOrigin 
JointOriginInput 
JointOrigins 
PhysicalProperties 
RigidGroup 
RigidGroups 
STEPImportOptions   ( CC ) 
SMTImportOptions   ( CC ) 
SATImportOptions   ( CC ) 
PhysicalProperties 
PhysicalProperties 
StringValueCommandInput  ( W ) 
ApplicationEvent 
DirectionCommandInput 
DistanceValueCommandInput 
ProgressDialog 
CAM  ( A ) 
CAMFolder 
CAMFolders 
CAMPatterns Operation 
ChildOperationList 
GenerateToolpathFuture 
Operations 
CAMPattern 
Setups 
Setup 
ColorProperty  ( CC ) 
AppearanceTextureProperty  ( CC ) 
AppearanceTexture  ( CC ) 
FavoriteAppearances 
FavoriteMaterials 
FilenameProperty  ( CC ) 
FloatProperty  ( CC ) 
IntegerProperty  ( CC ) 
SketchPointsHolePositionDefinition  ( DD ) 
StringProperty  ( CC ) 
ViewPort 
Camera 
ChoiceProperty  ( CC ) 
BooleanProperty  ( CC ) 
HolePositionDefinition  [ DD ] 
AtCenterHolePositionDefinition  ( DD ) 
OnEdgeHolePositionDefinition  ( DD ) 
PlaneAndOffsetsHolePositionDefinition  ( DD ) 
PointHolePositionDefinition  ( DD ) 
DocumentEvent 
SelectionEvent 
WebRequestEvent 
DropDownControl   ( V ) 
GridPreferences 
ProductUsageData 
CoilFeatures 
CoilFeature  ( K ) 
SketchOffsetCurvesDimension  ( T ) 
SketchOffsetDimension  ( T ) 
AreaProperties 
SweepFeatures 
SweepFeatureInput 
SweepFeature  ( K ) 
PatchFeatureInput 
ChordLengthFilletEdgeSet  ( Y ) 
VariableRadiusFilletEdgeSet  ( Y ) 
Snapshots 
Snapshot 
Components 
JointInput 
InterferenceResults 
InterferenceResult 
InterferenceInput 
FusionUnitsManager 
User 
ThreadDataQuery 
PatternElements 
PatternElement 
PatternElements 
PatternElement 
PatternElements 
PatternElement 
PatternElements 
PatternElement 
DXF 2 DImportOptions 
Miscellaneous 
ObjectCollection 
Attributes 
Attribute 
Color 
ValueInput 
Entity 
Path 
PathEntity 
ApplicationCommandEvent 
LoftCenterLineOrRail 
LoftDirectionEndCondition   ( EE ) 
LoftEndCondition  [ EE ] 
LoftFeatureInput 
LoftFreeEndCondition   ( EE ) 
LoftPointSharpEndCondition   ( EE ) 
LoftPointTangentEndCondition   ( EE ) 
LoftSection 
LoftSmoothEndCondition   ( EE ) 
LoftTangentEndCondition   ( EE ) 
TableCommandInput   ( W ) 
DataHub 
DataHubs 
DeleteFaceFeature   ( K ) 
SurfaceDeleteFaceFeature   ( K ) 
SurfaceDeleteFaceFeatures 
DeleteFaceFeatures 
LoftFeature   ( K ) 
LoftFeatures 
LoftCenterLineOrRails 
LoftSections 
ContactSet 
ContactSets 
OffsetFacesFeatures 
OffsetFacesFeature 
ContactSets 
ContactSet 
Palettes 
Palette  [ FF ] 
TableCommandInput  ( W ) 
AngleValueCommandInput  ( W ) 
LinearMarkingMenu 
MarkingMenuEvent 
RadialMarkingMenu 
MarkingMenuEventArgs 
CustomEvent 
DocumentReferences 
DocumentReference 
FromEntityStartDefinition  ( L ) 
OffsetStartDefinition  ( L ) 
ProfilePlaneStartDefinition  ( L ) 
SymmetricExtentDefinition  ( L ) 
ThroughAllExtentDefinition  ( L ) 
ToEntityExtentDefinition  ( L ) 
CopyPasteBodies 
CopyPasteBody 
CutPasteBodies 
CutPasteBody 
TextCommandPalette  ( FF ) 
MachiningTime 
FolderDialog 
Legend 
Base Class Objects : [ x ] 
Derived Objects : ( x ) 
Collection Objects : 
Standard Objects : 
Objects 
Object 
Modeling Related Objects :           
Assembly Related Objects :           
User Interface Related Objects :           
Construction Geometry Objects :           
Body Related Objects :           
Sketch Related Objects :           September 21 , 2017 
Surface Geometry 
Plane   ( J ) 
Sphere   ( J ) 
Torus   ( J ) 
Cylinder   ( J ) 
Cone  ( J ) 
EllipticalCone   ( J ) 
EllipticalCylinder   ( J ) 
NurbsSurface   ( J ) 
SurfaceEvaluator 
Surface  [ J ] 
3 D Wireframe 
Geometry 
Arc 3 D  ( H ) 
Circle 3 D   ( H ) 
Ellipse 3 D   ( H ) 
EllipticalArc 3 D   ( H ) 
Line 3 D   ( H ) 
NurbsCurve 3 D   ( H ) 
Point 3 D 
CurveEvaluator 3 D 
InfiniteLine 3 D   ( H ) 
Curve 3 D  [ H ] 
Custom Graphics 
CustomGraphicsGroup  ( GG ) 
CustomGraphicsGroups 
CustomGraphicsCurve  ( GG ) 
CustomGraphicsEntity  [ GG ] 
CustomGraphicsLines  ( GG ) 
CustomGraphicsMesh  ( GG ) 
CustomGraphicsPointSet  ( GG ) 
CustomGraphicsBRepBody  ( GG ) 
CustomGraphicsColorEffect  [ HH ] 
CustomGraphicsSolidColorEffect  ( HH ) 
CustomGraphicsVertexColorEffect  ( HH ) 
CustomGraphicsAppearanceColorEffect  ( HH ) 
CustomGraphicsBillBoard 
CustomGraphicsBasicMaterialColorEffect  ( HH ) 
CustomGraphicsViewPlacement 
CustomGraphicsViewScale 
CustomGraphicsGroup  ( GG ) 
CustomGraphicsGroups
```

------------------------------------------------------------------------

## Appendix B --- Instructions for Forge CAD coding agents

When using this reference:

-   Treat Sections 1 and 3 as the current Autodesk documentation map and
    source-derived implementation notes.
-   Treat Sections 2 and Appendix A as the historical object-model
    overview.
-   Confirm exact API members in the live Reference Manual before
    coding.
-   Prefer Autodesk's official sample code as a starting point, then
    adapt it to Forge CAD's typed command and verification architecture.
-   Keep Fusion API calls on Fusion's main thread.
-   Use a persistent add-in for the long-lived desktop connector.
-   Make document, design, component/occurrence and unit context
    explicit in every operation.
-   Preserve native parametric feature history and design intent
    wherever possible.
-   Verify the model after every write operation; never report success
    based only on a successful API return.
-   Record the Fusion version and relevant API/runtime context in bug
    reports and test evidence.
