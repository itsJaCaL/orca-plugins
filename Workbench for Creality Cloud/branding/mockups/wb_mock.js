const IMG = c => cover("box", c, {w:120, h:120, bg1:"#3a3f47", bg2:"#23272d"});
const slot = (l, colour, type, name) => ({label:l, colour, type, name, loaded:!!type});
const CFS = [{slots:[slot("1A","#c0392b","PLA","Red"), slot("1B","#f2f2f2","PLA","White"), slot("1C","#d4a62a","PLA","Gold"), slot("1D","#222222","PETG","Black")]}];
const base = {files:[], cfs:[], online:true, nozzle:25, nozzleTarget:0, bed:24, bedTarget:0, progress:0, tbId:"t"};
const PRINTERS = [
  Object.assign({}, base, {deviceName:"chris", name:"Chris", model:"K2 Plus", label:"Printing", thumbnail:IMG("#2bb5a0"), nozzle:221, nozzleTarget:220, bed:55, bedTarget:55, chamber:38,
    file:"Christmas_bauble_x4.gcode", progress:62, layer:118, totalLayer:190, timeLeft:5520, cfs:CFS, cfsConnected:true, files:[{name:"a"},{name:"b"},{name:"c"}], speed:100}),
  Object.assign({}, base, {deviceName:"larry", name:"Larry", model:"K1 Max", label:"Idle", thumbnail:IMG("#4a7fd6"), files:[{name:"a"}]}),
  Object.assign({}, base, {deviceName:"king", name:"King", model:"Creality Hi", label:"Paused", thumbnail:IMG("#d9a13a"), nozzle:205, nozzleTarget:220, bed:60, bedTarget:60,
    file:"Hex_bin_60mm_x6.gcode", progress:41, layer:70, totalLayer:170, timeLeft:4100, cfs:[{slots:[slot("1A","#3fa34d","PLA","Green"), slot("1B","#f2f2f2","PLA","White"), slot("1C",null,null,""), slot("1D","#8d5bd1","PLA","Purple")]}]}),
  Object.assign({}, base, {deviceName:"benny", name:"Benny", model:"K2 Plus", label:"Idle", thumbnail:IMG("#c94f7c"), cfs:CFS, cfsConnected:true}),
  Object.assign({}, base, {deviceName:"sparky", name:"Sparky", model:"SPARKX i7", label:"Offline", online:false, thumbnail:IMG("#8d8d8d")})];
const PLATES = [{path:"p1", plate:1, model:"Creality K2 Plus", preset:"0.20mm Standard", objects:["Hex bin 60 mm","Hex bin lid"], time:"1h 52m", weight:"38.4 g", sliced:Date.now()/1000-300}];
MOCK.onSend = m => {
  if (m.action === "ready") emit({type:"init", signedIn:true, nickname:"JaCaL", control:!!window.WB_CONTROL, macros:[{id:"m1", label:"Clean nozzle", gcode:"CLEAN_NOZZLE"}, {id:"m2", label:"Home all", gcode:"G28"}]});
  if (m.action === "printers") emit({type:"printers", printers:PRINTERS, at:Date.now()/1000});
  if (m.action === "plates") emit({type:"plates", plates:PLATES});
};
