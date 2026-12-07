package tk.horiuchi.pokecom;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.ObjectInputStream;
import java.io.ObjectOutputStream;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

import pokecomwin.compat.Context;

/**
 * SXBIN test harness (SharpFastBinaryReceiver, PC-1350-1360): runs one machine-code routine of a PC-1350 / PC-1360
 * in PokeComWin's emulator core (a bare CPU, no ROM start) and feeds a serial byte stream into the SIO RD pin of Port B.
 * Same idea as SBC Studio's SbcHeadless; kept here so the kit's test does not depend on that file.
 *
 *   java -cp PokeComWin.jar;classes tk.horiuchi.pokecom.SxHarness --model 1350|1360 --rom-dir DIR
 *        --load FILE:HEXADDR ... --call HEXADDR --serial FILE [--bit TICKS] [--lead TICKS] [--stop N]
 *        [--pause-after N:TICKS] [--gap TICKS] [--cut BYTES] [--brk-at TICKS] [--max-steps N] [--dump HEXADDR:LEN] ...
 *
 * The line is inverted as on the real port: idle 0, start bit 1, data bit 1 = 0. One bit lasts --bit emulator ticks
 * (iTick; PokeComWin's cycle model is not the real machine's, so the width is calibrated, see test_sxbin.py).
 * --lead     ticks of idle line before the first start bit
 * --stop     stop bits per byte (default 1); --stop-data: for the bytes after the header (can be below 1 to test the margin)
 * --pause-after N:T   T extra idle ticks after byte N (N = 9: after the header)
 * --gap T    extra idle ticks after every byte
 * --cut B    stop sending after B bytes (the line stays idle)
 * --brk-at T press BRK from tick T of the call
 * --iram-pattern  fill internal RAM &00-&3F with (i*7+3) before the call, to see what the routine changes
 *
 * With the ROM: --boot STEPS [--boot-key Y] [--save-state F | --load-state F] [--pre-type TEXT] [--type TEXT]
 *   [--run-steps N] [--serial-pc A:B] [--lcd]: boots the real ROM (or loads a booted machine), types BASIC at the prompt
 *   (as SBC Studio's SbcHeadless: a character is its key, {NAME} a key by name, {SHIFT} prefix), runs on N steps; no --call.
 *   --serial-pc A:B  the stream starts --lead ticks after the first Port B read by code at A..B (the receiver, when
 *                    BASIC's CALL gets there)
 * Output: "status=returned|timeout steps=N cycles=N", "reg ...", "iram hex", "dump ADDR hex".
 */
public final class SxHarness {
    private static Sc61860Base sc;
    private static long[] times;
    private static int[] levels;
    private static int idx;
    private static long t0;
    private static int mask;
    private static KeyboardBase kb;
    private static int model = 1350;
    private static int trigLo = -1, trigHi = -1;
    private static boolean anchored = true;
    private static long brkAtTicks = -1;

    public static void main(String[] args) throws Exception {
        String romDir = null, serial = null;
        long maxSteps = 5_000_000L, lead = 200, gap = 0, brkAt = -1;
        double bit = 60;
        int cut = -1, call = -1;
        double stop = 1, stopData = -1;
        boolean pattern = false, lcd = false;
        long boot = 0, runSteps = 0, keySteps = 3000, gapSteps = 15000, enterSteps = 60000;
        String bootKey = null, type = null, preType = null, saveState = null, loadState = null;
        List<String[]> loads = new ArrayList<>();
        List<int[]> dumps = new ArrayList<>();
        List<long[]> pauses = new ArrayList<>();
        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--model": model = Integer.parseInt(args[++i]); break;
                case "--rom-dir": romDir = args[++i]; break;
                case "--max-steps": maxSteps = Long.parseLong(args[++i]); break;
                case "--call": call = Integer.parseInt(args[++i], 16); break;
                case "--serial": serial = args[++i]; break;
                case "--bit": bit = Double.parseDouble(args[++i]); break;
                case "--lead": lead = Long.parseLong(args[++i]); break;
                case "--stop": stop = Double.parseDouble(args[++i]); break;
                case "--stop-data": stopData = Double.parseDouble(args[++i]); break;
                case "--gap": gap = Long.parseLong(args[++i]); break;
                case "--cut": cut = Integer.parseInt(args[++i]); break;
                case "--iram-pattern": pattern = true; break;
                case "--lcd": lcd = true; break;
                case "--boot": boot = Long.parseLong(args[++i]); break;
                case "--boot-key": bootKey = args[++i]; break;
                case "--save-state": saveState = args[++i]; break;
                case "--load-state": loadState = args[++i]; break;
                case "--type": type = args[++i]; break;
                case "--pre-type": preType = args[++i]; break;
                case "--run-steps": runSteps = Long.parseLong(args[++i]); break;
                case "--key-steps": keySteps = Long.parseLong(args[++i]); break;
                case "--gap-steps": gapSteps = Long.parseLong(args[++i]); break;
                case "--enter-steps": enterSteps = Long.parseLong(args[++i]); break;
                case "--serial-pc": {
                    String[] p = args[++i].split(":");
                    trigLo = Integer.parseInt(p[0], 16);
                    trigHi = Integer.parseInt(p[1], 16);
                    anchored = false;
                    break;
                }
                case "--brk-at": brkAt = Long.parseLong(args[++i]); break;
                case "--pause-after": {
                    String[] p = args[++i].split(":");
                    pauses.add(new long[] {Long.parseLong(p[0]), Long.parseLong(p[1])});
                    break;
                }
                case "--load": {
                    String s = args[++i];
                    int p = s.lastIndexOf(':');
                    loads.add(new String[] {s.substring(0, p), s.substring(p + 1)});
                    break;
                }
                case "--dump": {
                    String[] p = args[++i].split(":");
                    dumps.add(new int[] {Integer.parseInt(p[0], 16), Integer.parseInt(p[1])});
                    break;
                }
                default: throw new IllegalArgumentException("unknown option " + args[i]);
            }
        }
        brkAtTicks = brkAt;
        if (romDir != null) AppEnv.old_rom_path = romDir;
        SubActivityBase.cpuClockWait = 0;
        SubActivityBase.beep_enable = false;
        SubActivityBase.debug_info = false;
        Context ctx = new Context();
        if (model == 1350) {
            MainLoop1350.digi = new byte[600];
            kb = new KeyBoard1350();
            mask = 0x08;
            sc = new Sc61860_1350(ctx) {
                @Override protected void inb() { serialInb(); }
            };
        } else if (model == 1360) {
            MainLoop1360.digi = new byte[600];
            kb = new KeyBoard1360();
            mask = 0x20;
            sc = new Sc61860_1360(ctx) {
                @Override protected void inb() { serialInb(); }
            };
        } else {
            throw new IllegalArgumentException("model must be 1350 or 1360");
        }
        if (sc.halt) {
            System.out.println("status=norom");
            System.exit(2);
        }
        sc.setListener(() -> { });
        sc.CpuReset();
        long n = 0;
        if (loadState != null) {
            try (ObjectInputStream in = new ObjectInputStream(new FileInputStream(loadState))) {
                sc.restoreParam((Sc61860params) in.readObject());
                int[] ram = (int[]) in.readObject();
                System.arraycopy(ram, 0, Sc61860Base.mainram, 0, ram.length);
                n = in.readLong();
                sc.iTick = in.readInt();
            }
            sc.steps = n;
            if (model == 1360) ((Sc61860_1360) sc).bank = Sc61860Base.mainram[0x3400] & 7;
        } else if (boot > 0) {
            int bk = bootKey == null ? 0 : keyId(bootKey);
            long third = boot / 3;
            for (; n < boot; n++) {
                if (bk != 0 && n == third) kb.setBtnStatus(bk, true);
                if (bk != 0 && n == third + third / 2) kb.setBtnStatus(bk, false);
                step(n);
            }
        } else {
            sc.rreg = 0x5c;
        }
        if (saveState != null) {
            try (ObjectOutputStream out = new ObjectOutputStream(new FileOutputStream(saveState))) {
                out.writeObject(sc.saveParam());
                out.writeObject(Sc61860Base.mainram);
                out.writeLong(n);
                out.writeInt(sc.iTick);
            }
        }
        if (pattern) for (int j = 0; j < 0x40; j++) sc.iram[j] = (j * 7 + 3) & 0xff;
        if (preType != null) n = typeKeys(preType, n, keySteps, gapSteps, enterSteps);
        for (String[] l : loads) {
            byte[] data = Files.readAllBytes(new File(l[0]).toPath());
            int adr = Integer.parseInt(l[1], 16);
            for (int j = 0; j < data.length; j++) Sc61860Base.mainram[(adr + j) & 0xffff] = data[j] & 0xff;
        }
        if (serial != null) buildStream(Files.readAllBytes(new File(serial).toPath()), bit, lead, stop, stopData < 0 ? stop : stopData, gap, cut, pauses);
        else { times = new long[] {0}; levels = new int[] {0}; }
        t0 = sc.iTick;
        if (type != null) n = typeKeys(type, n, keySteps, gapSteps, enterSteps);
        for (long k = 0; k < runSteps; k++) step(n++);

        String status = "loaded";
        long used = 0;
        int cycles0 = sc.iTick;
        int retPc = sc.pc;
        if (call >= 0) {
            int r0 = sc.rreg;
            sc.rreg = sc.decr8(sc.rreg);
            sc.iramw(sc.rreg, (retPc >> 8) & 0xff);
            sc.rreg = sc.decr8(sc.rreg);
            sc.iramw(sc.rreg, retPc & 0xff);
            sc.pc = call & 0xffff;
            if (anchored) t0 = sc.iTick;
            status = "timeout";
            for (; used < maxSteps; used++) {
                step(n + used);
                if (sc.pc == retPc && sc.rreg == r0) {
                    used++;
                    status = "returned";
                    break;
                }
            }
        }
        StringBuilder out = new StringBuilder();
        out.append(String.format("status=%s steps=%d pc=%04X cycles=%d%n", status, used, sc.pc, sc.iTick - cycles0));
        out.append(String.format("reg A=%02X B=%02X I=%02X J=%02X X=%02X%02X Y=%02X%02X K=%02X L=%02X M=%02X N=%02X "
                        + "P=%02X Q=%02X R=%02X DP=%04X C=%d Z=%d%n",
                sc.iram[2], sc.iram[3], sc.iram[0], sc.iram[1], sc.iram[5], sc.iram[4], sc.iram[7], sc.iram[6],
                sc.iram[8], sc.iram[9], sc.iram[10], sc.iram[11], sc.preg, sc.qreg, sc.rreg, sc.dp, sc.cflag, sc.zflag));
        for (int[] d : dumps) {
            out.append(String.format("dump %04X ", d[0]));
            for (int j = 0; j < d[1]; j++) out.append(String.format("%02X", sc.memr((d[0] + j) & 0xffff)));
            out.append('\n');
        }
        out.append("iram ");
        for (int j = 0; j < 0x60; j++) out.append(String.format("%02X", sc.iram[j] & 0xff));
        out.append('\n');
        if (lcd) {
            byte[] digi = model == 1350 ? MainLoop1350.digi : MainLoop1360.digi;
            for (int y = 0; y < 32; y++) {
                out.append("lcd ");
                for (int x = 0; x < 150; x++) out.append((digi[150 * (y / 8) + x] & (1 << (y % 8))) != 0 ? '#' : '.');
                out.append('\n');
            }
        }
        System.out.print(out);
        System.out.flush();
        System.exit(status.equals("timeout") ? 1 : 0);
    }

    /** Port B read: only the RD pin is driven; A = port, Z from A. */
    private static void serialInb() {
        if (!anchored) {
            int pc = sc.pc;
            if (pc >= trigLo && pc <= trigHi) {
                t0 = sc.iTick;
                anchored = true;
            } else {
                sc.iramw(sc.AREG, 0);
                sc.zflag = 1;
                return;
            }
        }
        long t = (sc.iTick - t0) * 100L;
        while (idx + 1 < times.length && times[idx + 1] <= t) idx++;
        int a = levels[idx] != 0 ? mask : 0;
        sc.iramw(sc.AREG, a);
        sc.zflag = a == 0 ? 1 : 0;
    }

    /** One instruction; every 4000 instructions the 20 ms tick of the window's timer (500 ms TEST bit). */
    private static void step(long n) {
        if (brkAtTicks >= 0 && anchored) {          // BRK held for 3000 ticks only, so the ROM BASIC does not see it afterwards
            long dt = sc.iTick - t0;
            if (dt >= brkAtTicks && dt < brkAtTicks + 3000) sc.kon_cnt = 3; else if (dt >= brkAtTicks + 3000) sc.kon_cnt = 0;
        }
        if (n % 4000 == 0) sc.ticTac();
        sc.CpuRun();
    }

    private static int keyId(String name) throws Exception {
        Field f = R.id.class.getField("button" + name.toUpperCase());
        return f.getInt(null);
    }

    private static long typeKeys(String text, long n, long keySteps, long gapSteps, long enterSteps) throws Exception {
        for (int id : typedKeys(text)) {
            kb.setBtnStatus(id, true);
            for (long k = 0; k < keySteps; k++) step(n++);
            kb.setBtnStatus(id, false);
            long gap = id == R.id.buttonENTER || id == R.id.buttonMODE ? enterSteps : gapSteps;
            for (long k = 0; k < gap; k++) step(n++);
        }
        return n;
    }

    private static List<Integer> typedKeys(String text) throws Exception {
        List<Integer> ids = new ArrayList<>();
        for (int i = 0; i < text.length(); i++) {
            char c = Character.toUpperCase(text.charAt(i));
            String name;
            if (c == '{') {
                int e = text.indexOf('}', i);
                if (e < 0) throw new IllegalArgumentException("--type: { without }");
                name = text.substring(i + 1, e).toUpperCase();
                i = e;
            } else if (c == '\n') {
                name = "ENTER";
            } else if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) {
                name = String.valueOf(c);
            } else {
                switch (c) {
                    case ' ': name = "SPC"; break;
                    case '=': name = "EQ"; break;
                    case '+': name = "PLS"; break;
                    case '-': name = "MINUS"; break;
                    case '*': name = "MLT"; break;
                    case '/': name = "DIV"; break;
                    case '.': name = "DOT"; break;
                    case ',': name = "COMMA"; break;
                    case ';': name = "SCLN"; break;
                    case ':': name = "CLN"; break;
                    case '(': name = "K1"; break;
                    case ')': name = "K2"; break;
                    default: throw new IllegalArgumentException("--type: no key for '" + c + "'");
                }
            }
            int id = keyId(name);
            if (kb.getBtnIdx(id) < 0) throw new IllegalArgumentException("--type: the PC-" + model + " has no key " + name);
            ids.add(id);
        }
        return ids;
    }

    private static void buildStream(byte[] data, double bitTicks, long lead, double stop, double stopData, long gap, int cut, List<long[]> pauses) {
        long bit = Math.round(bitTicks * 100);
        lead *= 100; gap *= 100;
        List<long[]> ev = new ArrayList<>();
        ev.add(new long[] {0, 0});
        long t = lead;
        int n = cut >= 0 ? Math.min(cut, data.length) : data.length;
        for (int i = 0; i < n; i++) {
            int b = data[i] & 0xff;
            ev.add(new long[] {t, 1});
            t += bit;
            for (int k = 0; k < 8; k++) {
                ev.add(new long[] {t, ((b >> k) & 1) == 0 ? 1 : 0});
                t += bit;
            }
            ev.add(new long[] {t, 0});
            t += Math.round(bit * (i < 9 ? stop : stopData)) + gap;
            for (long[] p : pauses) if (p[0] == i + 1) t += p[1] * 100;
        }
        times = new long[ev.size()];
        levels = new int[ev.size()];
        for (int i = 0; i < times.length; i++) { times[i] = ev.get(i)[0]; levels[i] = (int) ev.get(i)[1]; }
        idx = 0;
    }
}
