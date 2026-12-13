const PLATE = {path:"C:\\Temp\\plate_1.gcode", label:"Plate 1 · Hex bin 60 mm", objects:["Hex bin 60 mm","Hex bin lid"], time:"1h 52m", total_grams:38.4,
  printer:"Creality K2 Plus", nozzle:"0.4", layer_height:"0.2", first_layer:"0.2", walls:3, top_layers:5, bottom_layers:4, infill:"15%", infill_pattern:"gyroid",
  support:"None", brim:"None", raft:false, ironing:false, bed_type:"Textured PEI", layers:170, height:"34.0", slicer:"OrcaSlicer 2.3.1",
  thumbnail: cover("box", "#2bb5a0", {w:300, h:300, bg1:"#2a2f36", bg2:"#1a1d22"}),
  filaments:[{slot:1,type:"PLA",vendor:"Creality",name:"Hyper PLA",colour_name:"Teal",grams:31.2,meters:10.4,pct:81,nozzle_temp:220,bed_temp:55},
             {slot:2,type:"PLA",vendor:"Creality",name:"Hyper PLA",colour_name:"White",grams:7.2,meters:2.4,pct:19,nozzle_temp:220,bed_temp:55}]};
MOCK.onSend = m => {
  if (m.action === "ready") emit({type:"init", version:"1.3.0", project:"Hex bin 60 mm", plates:[PLATE], plate:PLATE,
    prefs:{platform:"printables", license:"CC BY 4.0", links:"More bins: https://3droyallab.com", signoff:"Happy printing! JaCaL", emoji:true, tv_signed_in:true, helper_seen:"1.2"}});
  if (m.action === "auto_files") {
    emit({type:"file_ready", auto:true, id:"a1", name:"Hex bin 60 mm.stl", size:1.1e6});
    emit({type:"file_ready", auto:true, id:"a2", name:"Hex bin lid.stl", size:0.4e6});
    emit({type:"file_ready", auto:true, id:"a3", name:"Hex bin 60 mm.3mf", size:2.3e6, note:"Saved project"});
    emit({type:"auto_done", notes:[]});
  }
};
