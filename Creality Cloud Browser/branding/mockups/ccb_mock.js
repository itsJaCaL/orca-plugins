const C = ["#2bb5a0","#e0613f","#4a7fd6","#d9a13a","#8d5bd1","#3fa34d","#c94f7c","#5d6b7a"];
const MODELS = [
  ["Articulated dragon (print in place)","figure","figure",0,"Free","free",18420,3210],
  ["Hex storage bins, stackable","box","box",1,"Free","free",9312,1544],
  ["Low-poly planter set","vase","vase",2,"Free","free",7710,1290],
  ["Planetary gear fidget","gear","gear",3,"Premium","vip",5521,988],
  ["Desk organiser with drawers","box","box",4,"A$2.99","paid",3304,612],
  ["Christmas bauble, twist lock","sphere","sphere",6,"Free","free",12840,2201],
  ["Knight chess piece","figure","figure",7,"Free","free",4410,803],
  ["Cable tidy ring","torus","torus",5,"Free","free",2988,402],
  ["Spiral vase mode lamp shade","vase","vase",0,"Free","free",6120,1180],
  ["Gearbox demo, 3:1","gear","gear",2,"Premium","vip",2440,520],
  ["Mini bust: astronaut","figure","figure",1,"A$4.50","paid",1980,377],
  ["Snap-fit pill box","box","box",3,"Free","free",3570,640],
].map((a,i)=>({id:"m"+i,title:a[0],cover:cover(a[2],C[a[3]]),author:["PrintSmith","3D RoyaL Lab","LayerLad","Cubist","MakerMeg"][i%5],
  downloads:a[6].toLocaleString(),likes:a[7].toLocaleString(),priceLabel:a[4],priceKind:a[5],description:"Prints without supports at 0.2 mm layers. Tested on the K1 and K2 Plus.",covers:[]}));
const PRINTERS=[{deviceName:"k2",name:"K2 Plus",model:"F008",online:true,multicolor:true},{deviceName:"k1",name:"K1 Max",model:"F004",online:false}];
MOCK.onSend = m => {
  switch (m.action) {
    case "ready": emit({type:"init", signedIn:true, nickname:"JaCaL"}); break;
    case "taxonomy": emit({type:"taxonomy", categories:[{name:"Toys & Games",id:1,children:[]},{name:"Home & Garden",id:2,children:[]},{name:"Tools & Gadgets",id:3,children:[]},{name:"Art & Decor",id:4,children:[]},{name:"Seasonal",id:5,children:[]}], tags:[]}); break;
    case "acct_folders": emit({type:"acct_folders", folders:[{id:1,name:"Christmas gifts",count:14,public:true},{id:2,name:"Workshop",count:31}]}); break;
    case "detail": emit({type:"detail_result", modelId:m.modelId, files:[
      {name:"Dragon_K2_PLA_0.2mm.3mf", meta:"Print profile · K2 Plus · 0.2 mm · 4 h 12 min · 61 g", thumb:cover("figure",C[0])},
      {name:"Dragon_K1_PLA_0.16mm.3mf", meta:"Print profile · K1 · 0.16 mm · 5 h 40 min · 63 g", thumb:cover("figure",C[2])},
      {name:"dragon_body.stl", meta:"Model file · 14.2 MB"}]}); break;
    case "library": emit({type:"library", page:1, count:6, printers:PRINTERS, items:[
      {id:"g1",name:"Hex bin 60 mm_PLA_1h52m.gcode",printTime:6720,weight:38.4,material:"PLA",thumb:cover("box",C[1],{w:120,h:90})},
      {id:"g2",name:"Christmas bauble x4.gcode",printTime:14400,weight:52.1,material:"PLA",multiColor:true,thumb:cover("sphere",C[6],{w:120,h:90})},
      {id:"g3",name:"Planter low-poly.gcode",printTime:20100,weight:118,material:"PETG",thumb:cover("vase",C[2],{w:120,h:90})},
      {id:"g4",name:"Cable tidy ring x10.gcode",printTime:3300,weight:12.6,material:"PLA",thumb:cover("torus",C[5],{w:120,h:90})}]}); break;
    case "library_cfs": emit({type:"library_cfs", device:m.device, gcodeId:m.gcodeId, available:true,
      filaments:[{index:0,type:"PLA",color:"#c0392b"},{index:1,type:"PLA",color:"#f2f2f2"}],
      slots:[{slot:"1A",type:"PLA",name:"Red",color:"#c0392b"},{slot:"1B",type:"PLA",name:"White",color:"#f2f2f2"},{slot:"1C",type:"PETG",name:"Black",color:"#222"}],
      picks:{"0":"1A","1":"1B"}}); break;
    case "open_url": case "logout": break;
    default: emit({type:"search_result", models:MODELS});
  }
};
