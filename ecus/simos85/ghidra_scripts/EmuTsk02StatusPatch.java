// Compares the stock TSK_02 packer 80137a00 with the patched one (maps/low_speed_floors.md, edit C).
// Argument: the patched image. With a5a2 = 0 both frames must be identical. With a5a2 = 1 only the status and
// TSK_Zwangszusch_ESP may differ (both 0, status 3 kept). The checksum must be right in every case.
import ghidra.app.script.GhidraScript;
import ghidra.app.emulator.EmulatorHelper;
import ghidra.program.model.address.Address;
import java.nio.file.*;
public class EmuTsk02StatusPatch extends GhidraScript {
  static final long F=0x80137a00L,BUF=0xd00010f4L,SENT=0xd0003ff0L;
  Address A(long a){ return currentProgram.getAddressFactory().getDefaultAddressSpace().getAddress(a); }
  EmulatorHelper make(byte[] img) throws Exception { EmulatorHelper e=new EmulatorHelper(currentProgram);
    e.writeMemory(A(0x80137000L),java.util.Arrays.copyOfRange(img,0x137000,0x138000)); return e; }
  long enc(long a){ return (((a>>>28)&0xf)<<16)|((a>>>6)&0xffff); }
  void w(EmulatorHelper e,long a,int v,int n) throws Exception { byte[] b=new byte[n]; for(int i=0;i<n;i++) b[i]=(byte)(v>>(8*i)); e.writeMemory(A(a),b); }
  int steps;
  byte[] run(EmulatorHelper e,int[] v) throws Exception {
    e.writeMemory(A(0xd0000000L),new byte[0x10000]);
    long csa=0xd0004000L; for(int i=0;i<30;i++) w(e,csa+i*0x40,i<29?(int)enc(csa+(i+1)*0x40):0,4);
    e.writeRegister("FCX",enc(csa)); e.writeRegister("LCX",enc(csa+28*0x40)); e.writeRegister("PCXI",0L);
    e.writeRegister("a0",0xd0008000L); e.writeRegister("a1",0x80048000L); e.writeRegister("a8",0x80088800L);
    e.writeRegister("a4",BUF); e.writeRegister("a10",0xc03fc100L); e.writeRegister("a11",SENT); e.writeRegister("pc",F);
    w(e,0xd000a5a2L,v[0],1); w(e,0xd000b28dL,v[1],1); w(e,0xd000a58fL,v[2],1); w(e,0xd000a58cL,v[3],1); w(e,0xd000a58dL,v[4],1);
    w(e,0xd000a79fL,v[5],1); w(e,0xd0007cb8L,v[6],2); w(e,0xd000ad7aL,v[7],1); w(e,0xd000a852L,v[8],1); w(e,0xd000b0ddL,v[9],1);
    w(e,0xd000a35bL,v[10],1); w(e,0xd0007b70L,v[11],2); w(e,0xc03fc000L,0,4);
    for(steps=0;steps<20000;steps++){ if(e.readRegister("pc").longValue()==SENT) return e.readMemory(A(BUF),8);
      if(!e.step(monitor)) throw new Exception("fault @"+e.readRegister("pc").toString(16)+" "+e.getLastError()); }
    throw new Exception("budget"); }
  public void run() throws Exception {
    byte[] img=Files.readAllBytes(Paths.get(getScriptArgs()[0]));
    byte[] cur=new byte[0x1000]; EmulatorHelper s=new EmulatorHelper(currentProgram),p=make(img);
    java.util.Random r=new java.util.Random(1); int bad=0,n=0,masked=0,ds=0;
    for(int k=0;k<1500;k++){
      int[] v={k&1,(k>>1)&3,(k>>3)&1,(k>>4)&1,r.nextInt(2),r.nextInt(2),r.nextInt(0x10000),r.nextInt(20)==0?0:1,r.nextInt(20)==0?1:0,r.nextInt(16),r.nextInt(2),r.nextInt(0x10000)};
      byte[] a=run(s,v); int s1=steps; byte[] b=run(p,v); ds=Math.max(ds,steps-s1); byte[] w=a.clone();
      if(v[0]==1&&(w[2]&3)!=3){ if((w[2]&3)!=0) masked++; w[2]&=(byte)0xfc; w[6]&=(byte)0xbf; int c=0x0d; for(int i=1;i<8;i++) c^=w[i]; w[0]=(byte)c; }
      int c=0x0d; for(int i=1;i<8;i++) c^=b[i]; n++;
      if(!java.util.Arrays.equals(w,b)||(byte)c!=b[0]){ if(bad++<5) println("MISMATCH "+java.util.Arrays.toString(v)+" stock "+hex(a)+" patched "+hex(b)); }
      if(k==34||k==35||k==11||k==10) println("inputs "+java.util.Arrays.toString(v)+" stock "+hex(a)+" patched "+hex(b)); }
    println("cases "+n+", status hidden in "+masked+", mismatches "+bad+", extra instructions at most "+ds); s.dispose(); p.dispose(); }
  String hex(byte[] b){ StringBuilder t=new StringBuilder(); for(byte x:b) t.append(String.format("%02x ",x)); return t.toString(); }
}
