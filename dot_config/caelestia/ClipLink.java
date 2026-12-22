import android.app.KeyguardManager;
import android.content.*;
import android.os.*;
import android.util.Base64;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

public class ClipLink {
    static final String marker = "Caelestia-" + UUID.randomUUID();
    static ClipboardManager cm;
    static PowerManager power;
    static KeyguardManager guard;
    static volatile long alive;
    static boolean unlocked() {
        return SystemClock.elapsedRealtime()-alive < 12000 && power.isInteractive()
            && !guard.isDeviceLocked() && !guard.isKeyguardLocked();
    }
    static final java.util.regex.Pattern PRIVATE = java.util.regex.Pattern.compile(
        "(?i)-----BEGIN [A-Z ]*PRIVATE KEY|(?:sk-|tskey-|ghp_|github_pat_|AKIA)[\\w-]{14,}|"+
        "(?:密码|验证码|password|authorization|api[_-]?key|access[_-]?token)\\s*[:=： ]\\s*\\S+|^\\s*\\d{4,8}\\s*$");
    static boolean eligible(ClipDescription d) {
        return d!=null && !marker.equals(String.valueOf(d.getLabel())) &&
            d.hasMimeType("text/plain") &&
            (d.getExtras()==null || !d.getExtras().getBoolean("android.content.extra.IS_SENSITIVE",false));
    }
    static void changed() {
        if (!unlocked() || !eligible(cm.getPrimaryClipDescription())) return;
        ClipData clip = cm.getPrimaryClip();
        if (clip==null || clip.getItemCount()!=1 || !eligible(clip.getDescription())) return;
        ClipData.Item item = clip.getItemAt(0);
        if (item.getUri()!=null || item.getIntent()!=null || item.getText()==null || item.getText().length()>32768) return;
        if (PRIVATE.matcher(item.getText()).find()) return;
        byte[] buf = item.getText().toString().getBytes(StandardCharsets.UTF_8);
        if (buf.length>0 && buf.length<=32768 && unlocked()) {
            System.out.println("OPEN");
            System.out.println("TEXT "+Base64.encodeToString(buf,Base64.NO_WRAP));
        }
    }
    public static void main(String[] args) throws Exception {
        if (android.os.Process.myUid()!=2000) throw new IllegalStateException("shell required");
        Class<?> mem = Class.forName("com.android.internal.os.ApplicationSharedMemory");
        mem.getMethod("setInstance",mem).invoke(null,mem.getMethod("create").invoke(null));
        Looper.prepareMainLooper();
        Class<?> cls = Class.forName("android.app.ActivityThread");
        Object thread = cls.getMethod("systemMain").invoke(null);
        Context sys = (Context)cls.getMethod("getSystemContext").invoke(thread);
        Context ctx = sys.createPackageContext("com.android.shell",0);
        Context owner = new ContextWrapper(ctx) {
            public String getOpPackageName() { return "com.android.shell"; }
        };
        java.lang.reflect.Constructor<ClipboardManager> ctor = ClipboardManager.class.getDeclaredConstructor(Context.class,Handler.class);
        ctor.setAccessible(true);
        cm = ctor.newInstance(owner,new Handler(Looper.getMainLooper()));
        guard = ctx.getSystemService(KeyguardManager.class);
        power = ctx.getSystemService(PowerManager.class);
        alive = SystemClock.elapsedRealtime();
        if (args.length==1 && args[0].equals("probe")) {
            System.out.println(unlocked()?"OPEN":"LOCKED");
            System.exit(0);
        }
        Handler h = new Handler(Looper.getMainLooper());
        cm.addPrimaryClipChangedListener(ClipLink::changed);
        h.postDelayed(new Runnable(){
            public void run() {
                if (SystemClock.elapsedRealtime()-alive>13000) System.exit(0);
                h.postDelayed(this,2000);
            }
        },2000);
        new Thread(()->{
            try {
                BufferedReader in = new BufferedReader(new InputStreamReader(System.in,StandardCharsets.UTF_8));
                String line;
                while ((line=in.readLine())!=null) {
                    if (line.equals("PING")) {
                        alive=SystemClock.elapsedRealtime();
                        System.out.println(unlocked()?"OPEN":"LOCKED");
                    } else if (line.startsWith("SET ") && line.length()<=43700 && unlocked()) {
                        String value=new String(Base64.decode(line.substring(4),Base64.NO_WRAP),StandardCharsets.UTF_8);
                        h.post(()->{
                            if(unlocked()) {
                                cm.setPrimaryClip(ClipData.newPlainText(marker,value));
                                System.out.println("SET");
                            }
                        });
                    }
                }
            } catch(Exception ignored) {}
            System.exit(0);
        }).start();
        System.out.println(unlocked()?"OPEN":"LOCKED");
        Looper.loop();
    }
}
