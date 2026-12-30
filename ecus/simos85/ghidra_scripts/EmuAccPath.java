// End-to-end emulation of the ACC_01 -> engine-torque path in Simos8.5, one 10 ms-style cycle at a time:
//   80141904 speed/accel/vehicle-model estimator   (-> 7ce8 7cec 7cf8 7cfc 7cfe)
//   80141248 ACC status decode + overall ratio     (-> b29d a5a9 a5a7 b29c 7cd2 7cd6)
//   8013b0ec cruise plausibility word incl. debounced ECD availability (-> a558 -> a547, plain cruise control only)
//   8013a754 drag torque / actual torque           (-> 7c74 7c6e 7c76)
//   801408bc request conditioning + ECD debounce   (-> 7cc6 b296 a5a2 b298)
//   8013c5d4 accel -> drive torque / brake request (-> 7c8e 7c98 7ca4 7c9a)
//   8013ef46 cruise state machine                  (-> b28e 7caa 7cae a58c)
//   801411a4, 80141528 torque request output       (-> 7ccc 7ce0 a5ac)
// Every intermediate signal is produced by the firmware; only CAN/sensor/engine inputs are seeded.
//   8014614c cruise diagnoses, in "latch" mode only (-> aab5..aac5, fault word, status 3)
// ACC engages from standby at 30 km/h; that state is snapshotted and each case then runs at its own speed,
// ACC_01 acceleration, ESP ECD availability and 0x80043422 inhibit mask.
import ghidra.app.script.GhidraScript;
import ghidra.app.emulator.EmulatorHelper;
import ghidra.program.model.address.Address;
public class EmuAccPath extends GhidraScript {
  static final long SENT=0xd0003ff0L;
  static final long[] CHAIN={0x80141904L,0x80141248L,0x8013b0ecL,0x8013a754L,0x801408bcL,0x8013c5d4L,0x8013ef46L,0x801411a4L,0x80141528L};
  static final long[] INIT={0x801ab860L,0x801ac1b4L,0x801abf64L,0x801ab67cL,0x801abe80L,0x801abb6cL,0x801abc7cL,0x801abf54L,0x801abfe8L,0x801b7674L}; // module resets
  EmulatorHelper emu; String fault="";
  Address A(long a){ return currentProgram.getAddressFactory().getDefaultAddressSpace().getAddress(a); }
  void w8(long a,int v) throws Exception { emu.writeMemory(A(a),new byte[]{(byte)v}); }
  void w16(long a,int v) throws Exception { emu.writeMemory(A(a),new byte[]{(byte)v,(byte)(v>>8)}); }
  void w32(long a,long v) throws Exception { byte[] b=new byte[4]; for(int i=0;i<4;i++)b[i]=(byte)(v>>(8*i)); emu.writeMemory(A(a),b);}
  int r8(long a) throws Exception { return emu.readMemory(A(a),1)[0]&0xff; }
  int r16(long a) throws Exception { byte[] b=emu.readMemory(A(a),2); return (b[0]&0xff)|((b[1]&0xff)<<8); }
  int s16(long a) throws Exception { return (short)r16(a); }
  long enc(long a){ return (((a>>>28)&0xf)<<16)|((a>>>6)&0xffff);}
  void reset() throws Exception {
    for(long[] r: new long[][]{{0xc0000000L,0x10000},{0xc03f0000L,0x10000},{0xd0000000L,0x10000}}) emu.writeMemory(A(r[0]),new byte[(int)r[1]]);
    for(long a=0x80040000L;a<0x800a0000L;a+=0x1000){ byte[] b=new byte[0x1000]; currentProgram.getMemory().getBytes(A(a),b); emu.writeMemory(A(0xa0000000L|(a&0x1fffffffL)),b);}
  }
  // Ghidra 12.1's TriCore p-code is wrong for 32-bit saturating add/sub (ADDS.U returns 0xffffffff for any
  // positive sum), for the carry out of SUBX (inverted) and for MUL/MADD into a 64-bit register pair (product cut to
  // 32 bits), which breaks the firmware's 64-bit multiply/divide and scaling helpers.
  // Those instructions are executed here instead; selfTest() checks the math helpers against exact arithmetic.
  java.util.HashMap<Long,Object[]> ops=new java.util.HashMap<>(); static final Object[] NONE=new Object[0];
  Object[] decode(long pc){
    Object[] c=ops.get(pc); if(c!=null) return c; c=NONE;
    ghidra.program.model.listing.Instruction in=getInstructionAt(A(pc));
    if(in!=null){ String m=in.getMnemonicString();
      if(m.equals("subx")){ int n=in.getNumOperands(); c=new Object[]{m,in.getOpObjects(0)[0],in.getOpObjects(n-2)[0],in.getOpObjects(n-1)[0],(long)in.getLength()}; }
      else if(m.matches("(mul|madd|msub)(\\.u)?")&&in.getOpObjects(0)[0].toString().startsWith("e")){ int n=in.getNumOperands();
        c=new Object[]{m,in.getOpObjects(0)[0],in.getOpObjects(n-2)[0],in.getOpObjects(n-1)[0],(long)in.getLength(),n==4?in.getOpObjects(1)[0]:null}; }
      else if(m.matches("(adds|subs|rsubs)(\\.u)?")){ int n=in.getNumOperands(); c=new Object[]{m,in.getOpObjects(0)[0],in.getOpObjects(n-2)[0],in.getOpObjects(n-1)[0],(long)in.getLength()}; }
      else if(m.matches("(adds|subs|muls|madds|msubs|shas|abss|absdifs|sat).*")) seen.add(m); }
    ops.put(pc,c); return c;
  }
  java.util.TreeSet<String> seen=new java.util.TreeSet<>();
  long val(Object o,boolean u) throws Exception { long v= o instanceof ghidra.program.model.lang.Register r ? emu.readRegister(r).longValue() : ((ghidra.program.model.scalar.Scalar)o).getSignedValue(); return u? v&0xffffffffL : (int)v; }
  boolean stepFixed(long pc) throws Exception {
    Object[] o=decode(pc); if(o==NONE) return emu.step(monitor);
    if(o.length==5&&o[0].equals("subx")){ long psw=emu.readRegister("PSW").longValue(), q=(val(o[2],false)&0xffffffffL)+(~val(o[3],false)&0xffffffffL)+1;
      emu.writeRegister((ghidra.program.model.lang.Register)o[1],q&0xffffffffL); emu.writeRegister("PSW",(psw&0x7fffffffL)|(((q>>>32)&1)<<31)); emu.writeRegister("pc",pc+(Long)o[4]); return true; }
    String m=(String)o[0]; boolean u=m.endsWith(".u"); long x=val(o[2],u),y=val(o[3],u);
    ghidra.program.model.lang.Register dst=(ghidra.program.model.lang.Register)o[1];
    if(o.length==6){ // 32x32->64 multiply / multiply-accumulate
      java.math.BigInteger a=o[5]==null?java.math.BigInteger.ZERO:emu.readRegister((ghidra.program.model.lang.Register)o[5]), p=java.math.BigInteger.valueOf(x).multiply(java.math.BigInteger.valueOf(y));
      emu.writeRegister(dst,(m.startsWith("msub")?a.subtract(p):a.add(p)).and(java.math.BigInteger.ONE.shiftLeft(64).subtract(java.math.BigInteger.ONE))); emu.writeRegister("pc",pc+(Long)o[4]); return true; }
    long r=m.startsWith("adds")?x+y:m.startsWith("subs")?x-y:y-x; r=u?Math.max(0,Math.min(0xffffffffL,r)):Math.max(Integer.MIN_VALUE,Math.min(Integer.MAX_VALUE,r));
    emu.writeRegister((ghidra.program.model.lang.Register)o[1],r&0xffffffffL); emu.writeRegister("pc",pc+(Long)o[4]); return true;
  }
  void expect(long f,long want,int... d) throws Exception { for(int i=0;i<4;i++) emu.writeRegister("d"+(4+i),i<d.length?d[i]&0xffffffffL:0L);
    call(f); int got=(int)emu.readRegister("d2").longValue(); if(got!=(int)want||!fault.isEmpty()) println(String.format("SELFTEST FAIL %x%s got %d want %d %s",f,java.util.Arrays.toString(d),got,want,fault)); }
  void selfTest() throws Exception {
    expect(0x800a6238L,1599,18816000,0,11765,0); expect(0x800a623eL,-1599,-18816000,-1,11765,0); expect(0x800a6356L,3765,18816000,0,11765,0);
    expect(0x800a4770L,1599,16000,1176,11765); expect(0x800a4770L,-1599,16000,-1176,11765); expect(0x800a4770L,2150,3000,43,60); expect(0x800a4770L,-2150,3000,-43,60); expect(0x800a4770L,-51200000,6400000,-8000,1000); expect(0x800a4070L,1048576,1<<30,1<<20,1<<30); expect(0x800a4070L,1599,16000,1176,11765);
    expect(0x800a41c0L,-1599,16000,-1176,11765); expect(0x800a61e0L,-1599,-18816000,11765); expect(0x800a61c8L,-599,-35290000,58823); expect(0x800a61c8L,400,23540000,58823); expect(0x800a314cL,60,10,20,30); expect(0x800a314cL,-1,-10,20,30);
    println("math self-test done"); }
  void call(long entry) throws Exception {
    long csa=0xd0004000L; int n=82; for(int i=0;i<n;i++) w32(csa+i*0x40, i<n-1?enc(csa+(i+1)*0x40):0);
    emu.writeRegister("FCX",enc(csa)); emu.writeRegister("LCX",enc(csa+(n-2)*0x40)); emu.writeRegister("PCXI",0L);
    emu.writeRegister("a0",0xd0008000L); emu.writeRegister("a1",0x80048000L); emu.writeRegister("a8",0x80088800L);
    emu.writeRegister("a10",0xc03fc100L); emu.writeRegister("a11",SENT); emu.writeRegister("pc",entry);
    for(int i=0;i<400000;i++){ emu.run(monitor); long pc=emu.readRegister("pc").longValue()&0xffffffffL; if(pc==SENT) return;
      if(decode(pc)==NONE||!stepFixed(pc)){ fault=String.format("stopped %x@%x %s",entry,pc,emu.getLastError()); return; } }
    fault=String.format("budget %x",entry);
  }
  void inputs(double kmh,int status,double accel,boolean ecdOk,int mask) throws Exception {
    w8(0xd000ad0fL,1); w8(0xd000a757L,1); w8(0xd000a756L,0); w8(0xd000a5a8L,0);  // ACC coded, ACC_01 mode
    w8(0xd000a736L,1); w8(0xd000a73bL,1); w8(0xd000a753L,1); w8(0xd000a741L,1);     // automatic gearbox -> b29c=1
    w8(0xd000b027L,1); w8(0xd000ad84L,1);                                         // forward drive, 1st gear
    w16(0xd0005618L,(int)Math.round(kmh*100)); w16(0xd00082a2L,900);                         // ego speed, engine 900 rpm
    w8(0xd000a16fL,1); w8(0xd0009f57L,1); w8(0xd000a5afL,1);                       // engine running, warm-up done, ready
    w8(0xd00086aeL,0x40); w8(0xd000b1c7L,1);                                       // DCC output port ok; see b1c7 note in acc_flow.md
    for(long a: new long[]{0xd0007b28L,0xd0007fecL,0xd0007a84L,0xd00082d8L,0xd000737cL,0xd0007b12L}) w16(a,12800); // max torques
    w16(0xd0007b14L,-1280); w16(0xd0009e18L,-1280); w16(0xd0007a7aL,320); w16(0xd000741cL,1000);                       // drag, actual
    w16(0xd0007e84L,0);                                                            // accelerator pedal released
    w8(0xd000b057L,status); w16(0xd0007bacL,(int)Math.round((accel+7.22)/0.005));  // ACC_01
    w8(0xd000b3e5L,60); w8(0xd000b3e6L,60); w8(0xd000b06aL,0); w8(0xd000a7afL,accel<-0.3?1:0);
    w8(0xd000a4ebL,ecdOk?1:0); w8(0xd000a4f2L,ecdOk?0:1);                          // ESP_05
    w8(0x80043422L,mask); w8(0xa0043422L,mask);
  }
  // RAM snapshot of the engaged-at-30 km/h state, so each case only runs its own cycles
  static final long[][] RAM={{0xc0000000L,0x10000},{0xd0000000L,0x10000}};
  byte[][] snap=new byte[2][];
  void cycle() throws Exception { for(long f: CHAIN){ call(f); if(!fault.isEmpty()) return; } }
  void engage() throws Exception {
    reset(); for(long f: INIT) call(f);
    for(int c=0;c<5;c++){ inputs(30,2,0,true,0xEF); cycle(); }
    for(int c=0;c<15;c++){ inputs(30,3,0,true,0xEF); cycle(); }
    println("engaged: state="+r8(0xd000b28eL)+" "+fault);
    for(int i=0;i<2;i++) snap[i]=emu.readMemory(A(RAM[i][0]),(int)RAM[i][1]);
  }
  String run(double kmh,double accel,boolean ecdOk,int mask,int cycles,boolean trace,boolean rearm) throws Exception {
    for(int i=0;i<2;i++) emu.writeMemory(A(RAM[i][0]),snap[i]);
    fault=""; StringBuilder seq=new StringBuilder("1"); int last=1;
    for(int c=0;c<cycles&&fault.isEmpty();c++){
      inputs(kmh,rearm&&c<10?2:3,accel,ecdOk,mask);   // rearm: 10 cycles ACC standby, then active, at this speed
      if(c==0){ // settle the speed estimator at the new speed (no fake deceleration from the step)
        int v=(int)Math.round(kmh*100); w16(0xd0007ce8L,v); w16(0xd0007ceaL,0x8000); w16(0xd0007cecL,0x8000);
        for(long x=0xc00011baL;x<0xc00011e6L;x+=2) w16(x,0x8000); for(long x=0xc00011e6L;x<0xc00011fcL;x+=2) w16(x,v); }
      cycle();
      int st=r8(0xd000b28eL); if(st!=last){ seq.append(String.format(">%d@%d",st,c)); last=st; }
      if(trace) println(c+" "+line(kmh,accel,ecdOk,mask,seq.toString())+String.format(" | d11d2=%d d11d9=%d d11db=%d 1112=%d 1100=%d 10c0=%d 10c2=%d 10d4=%d 10d8=%d 10da=%d c94=%04x c8a=%04x 10be=%d 1110=%d 110e=%d 11ce=%d 7cfe=%d c90=%d a57c=%d a595=%d 7cf8=%d",
        r8(0xd00011d2L),r8(0xd00011d9L),r8(0xd00011dbL),s16(0xc0001112L),s16(0xc0001100L),s16(0xc00010c0L),s16(0xc00010c2L),s16(0xc00010d4L),s16(0xc00010d8L),s16(0xc00010daL),r16(0xd0007c94L),r16(0xd0007c8aL),s16(0xc00010beL),s16(0xc0001110L),s16(0xc000110eL),r8(0xd00011ceL),s16(0xd0007cfeL),s16(0xd0007c90L),r8(0xd000a57cL),r8(0xd000a595L),r16(0xd0007cf8L)));
    }
    return line(kmh,accel,ecdOk,mask,seq.toString());
  }
  String line(double kmh,double accel,boolean ecdOk,int mask,String seq) throws Exception {
    return String.format("%5.1f %+5.2f %4s 0x%02x | st %-12s b296=%d raw=%02x eff=%02x b291=%02x | set=%+.2f act=%+.2f ratio=%d drag=%d lim=%d c98=%d ca4=%d caa=%d | REQ=%d a5ac=%d brakeEn=%d brake=%+.2f %s",
      kmh,accel,ecdOk?"ok":"gone",mask,seq,r8(0xd000b296L),r8(0xd0001169L),r8(0xd0001160L),r8(0xd000b291L),
      (r16(0xd0007c8eL)-0x8000)*850e-6,(r16(0xd0007cecL)-0x8000)*850e-6,r16(0xd0007cd2L),s16(0xd0007c74L),s16(0xd0007c9eL),s16(0xd0007c98L),
      s16(0xd0007ca4L),s16(0xd0007caaL),r16(0xd0007ce0L),r8(0xd000a5acL),r8(0xd000a58cL),(r16(0xd0007c9aL)-0x8000)*850e-6,fault);
  }
  // Command-range monitor: 10 cycles at 0, `hold` cycles at the raw command (0.005 m/s2 steps from 0), then 60 cycles
  // back at 0, with the diagnosis function 8014614c (AC_MIN_CRU / AC_MAX_CRU) running after the chain each cycle.
  String latch(double kmh,int raw,int hold,boolean ecdOk,int mask) throws Exception {
    for(int i=0;i<2;i++) emu.writeMemory(A(RAM[i][0]),snap[i]);
    fault=""; StringBuilder b=new StringBuilder(); String prev="";
    for(int c=0;c<20+hold+(hold<20?50:0)&&fault.isEmpty();c++){
      inputs(kmh,3,c>=10&&c<10+hold?raw*0.005:0,ecdOk||c<10,mask);
      w8(0xd000a4f1L,1); w8(0xd000a4eeL,0);
      w8(0xd000ad0fL,1); w8(0xd000ad20L,1); w8(0xd000a16eL,0); w8(0xd000aa39L,0); w8(0xd000a3b4L,1); w8(0xd000b3f9L,4); // b3f9: lever variant consistent with ACC coding
      if(c==0){ int v=(int)Math.round(kmh*100); w16(0xd0007ce8L,v); w16(0xd0007ceaL,0x8000); w16(0xd0007cecL,0x8000);
        for(long x=0xc00011baL;x<0xc00011e6L;x+=2) w16(x,0x8000); for(long x=0xc00011e6L;x<0xc00011fcL;x+=2) w16(x,v); }
      cycle(); if(!fault.isEmpty()) break; call(0x8014614cL);
      String now=String.format("viol=%d/%d err=%d/%d faultword=%04x/%02x a59c=%d state=%d tsk=%d b299=%02x a5a1=%d a58c=%d a5ac=%d",r8(0xd000a580L),r8(0xd000a581L),r8(0xd000aabeL),r8(0xd000aabfL),r16(0xc000118aL),r8(0xd00016e9L),r8(0xd000a59cL),r8(0xd000b28eL),r8(0xd000b28dL),r8(0xd000b299L),r8(0xd000a5a1L),r8(0xd000a58cL),r8(0xd000a5acL));
      if(!now.equals(prev)){ b.append(" ; c"+(c-10)+": "+now); prev=now; }
    }
    return String.format("raw %+d (%+.3f) x%d, limits %+.2f/%+.2f",raw,raw*0.005,hold,(r16(0xc00010b2L)-0x8000)*850e-6,(r16(0xc00010e4L)-0x8000)*850e-6)+b+" "+fault;
  }
  // Drive profile with changing speed. Cal bytes are patched first ("addr=val,..." or "-"). Each phase is
  // kmh0:kmh1:cycles:accel:brake:stop[:status[:esp]] with 20 ms per cycle; ECD is withdrawn below 15 km/h as on the car.
  // brake: 0 = no braking, 1 = ESP brakes on EPB_01 below 15 km/h (pressure, no ESP_Verz_TSK_aktiv).
  // esp (8th field, optional): ESP_05 overrides: K = ESP_Konsistenz_TSK, E = ECD_Fehler, A = ECD reported available, V = ESP_Verz_TSK_aktiv stays 0.
  // stop: 1 = ACC_Anhalten and ACC_Minimale_Bremsung set. status: ACC_Status_ACC, 3 = active (default), 2 = standby. The diagnosis function runs every cycle.
  void profile(String cal,String[] ph) throws Exception {
    for(int i=0;i<2;i++) emu.writeMemory(A(RAM[i][0]),snap[i]);
    int mask=0xEF; if(!cal.equals("-")) for(String c: cal.split(",")){ String[] k=c.split("="); long a=Long.parseLong(k[0],16); int v=Integer.parseInt(k[1],16);
      if(a==0x80043422L) mask=v; w8(a,v); w8(a|0x20000000L,v); }
    String prev=""; int n=0; fault=""; int every=getScriptArgs()[0].equals("profile5")?5:25;
    for(String p: ph){ String[] f=p.split(":"); double v0=Double.parseDouble(f[0]),v1=Double.parseDouble(f[1]),acc=Double.parseDouble(f[3]); int cyc=Integer.parseInt(f[2]);
      println("phase "+p);
      for(int c=0;c<cyc&&fault.isEmpty();c++,n++){
        double v=v0+(v1-v0)*c/cyc; boolean ok=v>=15; int req=r8(0xd000a58cL);
        inputs(v,f.length>6?Integer.parseInt(f[6]):3,acc,ok,mask); w8(0xd000a4ebL,ok&&req!=0?1:0); w8(0xd000a4f1L,(ok&&req!=0)||f[4].equals("1")?1:0);
        w8(0xd000a4f5L,0); w8(0xd000a4f4L,0); if(f.length>7) for(char o: f[7].toCharArray()){ if(o=='K') w8(0xd000a4f5L,1); if(o=='E') w8(0xd000a4f4L,1); if(o=='A') w8(0xd000a4f2L,0); if(o=='V') w8(0xd000a4ebL,0); }
        w8(0xd000a7aeL,Integer.parseInt(f[5])); w8(0xd000a7afL,Integer.parseInt(f[5]));
        w8(0xd000a4eeL,0); w8(0xd000ad20L,1); w8(0xd000a16eL,0); w8(0xd000aa39L,0); w8(0xd000a3b4L,1); w8(0xd000b3f9L,4);
        if(n==0){ int q=(int)Math.round(v*100); w16(0xd0007ce8L,q); w16(0xd0007ceaL,0x8000); w16(0xd0007cecL,0x8000);
          for(long x=0xc00011baL;x<0xc00011e6L;x+=2) w16(x,0x8000); for(long x=0xc00011e6L;x<0xc00011fcL;x+=2) w16(x,q); }
        cycle(); if(!fault.isEmpty()) break; call(0x8014614cL);
        String now=String.format("state=%d status=%d a547=%d b299=%02x 278/279=%d%d b296=%d brakeEn=%d fault=%04x/%02x dev290/291/281=%d%d%d",r8(0xd000b28eL),r8(0xd000b28dL),r8(0xd000a547L),r8(0xd000b299L),r8(0xd000aab6L),r8(0xd000aab7L),r8(0xd000b296L),r8(0xd000a58cL),r16(0xc000118aL),r8(0xd00016e9L),r8(0xd000a582L),r8(0xd000a583L),r8(0xd000a57fL));
        if(!now.equals(prev)||c%every==0||c==cyc-1) println(String.format("  t=%5.2f v=%4.1f set=%+.2f act=%+.2f REQ=%d a5ac=%d brake=%+.2f | %s",n*0.02,v,(r16(0xd0007c94L)-0x8000)*850e-6,(r16(0xd0007cecL)-0x8000)*850e-6,r16(0xd0007ce0L),r8(0xd000a5acL),(r16(0xd0007c9aL)-0x8000)*850e-6,now));
        prev=now; } }
    if(!fault.isEmpty()) println("FAULT "+fault);
  }
  // Replays logged inputs, one CSV row per 20 ms cycle, and prints the controller's terms next to the logged result. Columns:
  // t, speed 0.01 km/h, rpm, ACC_01 accel raw, status, jerk raw neg, pos, ACC_Minimale_Bremsung, ACC_Anhalten, driver (pedal) net torque 1/32 Nm, drag 1/32 Nm (negative),
  // minimum torque 1/32 Nm, ESP_Verz_TSK_aktiv, ESP_Status_Bremsdruck, ECD_nicht_verfuegbar, ESP_Laengsbeschl raw, payload raw[, logged torque demand in 2 Nm at the wheel: sets the integrator]. A row "# text" restores the engaged state.
  void replay(String csv,String out,String cal) throws Exception {
    boolean i0=false; // "i0" in the cal list: experiment, no positive integrator
    if(!cal.equals("-")) for(String c: cal.split(",")){ if(c.equals("i0")){ i0=true; continue; } String[] k=c.split("="); long a=Long.parseLong(k[0],16); int v=Integer.parseInt(k[1],16); w8(a,v); w8(a|0x20000000L,v); }
    java.io.PrintWriter o=new java.io.PrintWriter(new java.io.FileWriter(out),true); boolean first=true; int n=0; o.println("t,state,en,set,c94,act,ratio,c0,p,i,c98,c90,ca6,c74,c6e,c2,c9e,caa,c113c,ce0,c9a,cae,cb8,cfe,cf4,cf8,c8c,d11d3,d11cb,d11d2");
    for(String l: java.nio.file.Files.readAllLines(java.nio.file.Paths.get(csv))){
      if(l.startsWith("#")){ for(int i=0;i<2;i++) emu.writeMemory(A(RAM[i][0]),snap[i]); first=true; fault=""; o.println(l); continue; }
      if(!fault.isEmpty()) continue;
      String[] f=l.split(","); int[] x=new int[f.length]; for(int i=1;i<f.length;i++) x[i]=Integer.parseInt(f[i]);
      inputs(x[1]/100.0,x[4],0,x[14]==0,r8(0x80043422L)); w16(0xd0007bacL,x[3]); w16(0xd00082a2L,x[2]); w8(0xd000b3e5L,x[5]); w8(0xd000b3e6L,x[6]);
      w8(0xd000a7afL,x[7]); w8(0xd000a7aeL,x[8]); w16(0xd000741cL,x[9]); w16(0xd0007b14L,x[10]); w16(0xd0009e18L,x[10]); w16(0xd0007a7aL,x[11]);
      w8(0xd000a4ebL,x[12]); w8(0xd000a4f1L,x[13]); w8(0xd000a4f2L,x[14]); w16(0xd0007c34L,x[15]); w8(0xd000b1d7L,0x80); w16(0xd0007b6cL,x[16]);
      if(first){ int v=x[1]; w16(0xd0007ce8L,v); w16(0xd0007ceaL,0x8000); w16(0xd0007cecL,0x8000);
        for(long y=0xc00011baL;y<0xc00011e6L;y+=2) w16(y,0x8000); for(long y=0xc00011e6L;y<0xc00011fcL;y+=2) w16(y,v); first=false; }
      cycle(); n++; if(!fault.isEmpty()){ o.println("FAULT "+fault); println("FAULT "+l+" "+fault); continue; }
      if(i0&&r8(0xc00010a7L)<0x80) w32(0xc00010a4L,0);
      if(f.length>17) w32(0xc00010a4L,64L*(x[17]-s16(0xc00010c0L)-s16(0xc00010d4L)/4)); // set the integrator once from the logged torque demand
      double k=850e-6; int ia=r16(0xc00010a4L)|(r16(0xc00010a6L)<<16);
      o.println(String.format("%s,%d,%d,%.3f,%.3f,%.3f,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%.3f,%.3f,%.3f,%d,%d,%d,%d,%d,%d,%d",f[0],r8(0xd000b28eL),r8(0xd000a58cL),(r16(0xd0007c8eL)-0x8000)*k,(r16(0xd0007c94L)-0x8000)*k,(r16(0xd0007cecL)-0x8000)*k,
        r16(0xd0007cd2L),s16(0xc00010c0L),s16(0xc00010d4L),ia,s16(0xd0007c98L),s16(0xd0007c90L),s16(0xd0007ca6L),s16(0xd0007c74L),s16(0xd0007c6eL),s16(0xc00010c2L),s16(0xd0007c9eL),s16(0xd0007caaL),s16(0xc000113cL),r16(0xd0007ce0L),
        (r16(0xd0007c9aL)-0x8000)*k,(r16(0xd0007caeL)-0x8000)*k,(r16(0xd0007cb8L)-0x8000)*k,s16(0xd0007cfeL),s16(0xd0007cf4L),r16(0xd0007cf8L),s16(0xd0007c8cL),r8(0xd00011d3L),r8(0xd00011cbL),r8(0xd00011d2L)));
    }
    o.close(); println("replayed "+n+" cycles");
  }
  // args: "replay <in.csv> <out.csv> <cal|->"  or
  // args: "profile[5] <cal|-> <phase> [<phase> ...]"  or  "latch <kmh> <holdCycles> <ok|gone> <maskHex> <raw> [<raw> ...]"  or  "trace <kmh> <accel> <ok|gone> <maskHex> <cycles>"  or  "<accel> <cycles> <kmh> [<kmh> ...]"
  public void run() throws Exception {
    emu=new EmulatorHelper(currentProgram);
    try{ System.setErr(new java.io.PrintStream(new java.io.OutputStream(){public void write(int b){}})); }catch(Throwable t){}
    // native run between the instructions that need fixing; each of them and the return address is a breakpoint
    int nb=0; for(ghidra.program.model.listing.Instruction in: currentProgram.getListing().getInstructions(new ghidra.program.model.address.AddressSet(A(0x80080000L),A(0x801fffffL)),true)) if(decode(in.getAddress().getOffset())!=NONE){ emu.setBreakpoint(in.getAddress()); nb++; }
    emu.setBreakpoint(A(SENT)); println(nb+" fixed-up instructions");
    String[] a=getScriptArgs(); selfTest(); engage();
    if(a[0].equals("replay")) replay(a[1],a[2],a[3]);
    else if(a[0].startsWith("profile")) profile(a[1],java.util.Arrays.copyOfRange(a,2,a.length));
    else if(a[0].equals("trace")) run(Double.parseDouble(a[1]),Double.parseDouble(a[2]),a[3].equals("ok"),Integer.parseInt(a[4],16),Integer.parseInt(a[5]),true,false);
    else if(a[0].equals("latch")) for(int i=5;i<a.length;i++) println(latch(Double.parseDouble(a[1]),Integer.parseInt(a[i]),Integer.parseInt(a[2]),a[3].equals("ok"),Integer.parseInt(a[4],16)));
    else for(int i=2;i<a.length;i++) for(int k=0;k<4;k++)
      println((k==3?"rearm ":"      ")+run(Double.parseDouble(a[i]),Double.parseDouble(a[0]),k==0,k>=2?0xEB:0xEF,Integer.parseInt(a[1]),false,k==3));
    if(!seen.isEmpty()) println("other saturating instructions executed as-is: "+seen);
    emu.dispose();
  }
}
