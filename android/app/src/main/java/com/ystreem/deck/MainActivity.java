package com.ystreem.deck;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebChromeClient;
import android.webkit.ValueCallback;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;
import android.widget.Button;
import android.widget.LinearLayout;
import android.view.Gravity;
import android.content.Context;
import android.os.Vibrator;
import android.os.VibrationEffect;
import java.util.regex.Pattern;

public class MainActivity extends Activity {
    private static final String BASE = "http://127.0.0.1:8767/";
    private static final Pattern TOKEN = Pattern.compile("[A-Za-z0-9_-]{32,100}");
    private WebView web;
    private static final int PICK_ICON=1207;
    private ValueCallback<Uri[]> fileChoice;
    private LinearLayout offline;
    private boolean immersive=true;
    private boolean failed=false;
    private boolean destroyed=false;
    private String pairing="";
    private final Handler handler=new Handler(Looper.getMainLooper());
    private final Runnable retry=new Runnable(){public void run(){if(!destroyed&&failed){openDeck();handler.postDelayed(this,3000);}}};
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        pairing=getPreferences(MODE_PRIVATE).getString("pairing","");
        acceptIntent(getIntent());
        FrameLayout frame=new FrameLayout(this);frame.setBackgroundColor(Color.rgb(14,16,20));
        web=new WebView(this);web.setBackgroundColor(Color.rgb(14,16,20));
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.getSettings().setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> callback,FileChooserParams params){
                if(fileChoice!=null)fileChoice.onReceiveValue(null);
                fileChoice=callback;
                try{
                    Intent chooser=new Intent(Intent.ACTION_OPEN_DOCUMENT);
                    chooser.addCategory(Intent.CATEGORY_OPENABLE);
                    chooser.setType("image/*");
                    chooser.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    startActivityForResult(chooser,PICK_ICON);
                }
                catch(android.content.ActivityNotFoundException e){fileChoice.onReceiveValue(null);fileChoice=null;}
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(),"DeckApp");
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest r){return !allowed(r.getUrl());}
            @Override public void onReceivedError(WebView view,WebResourceRequest r,WebResourceError error){
                if(r.isForMainFrame()){showOffline();handler.removeCallbacks(retry);handler.postDelayed(retry,3000);}
            }
            @Override public void onPageFinished(WebView v,String url){
                if(allowed(Uri.parse(url))&&!failed) offline.setVisibility(View.GONE);
            }
        });
        frame.addView(web,new FrameLayout.LayoutParams(-1,-1));
        offline=new LinearLayout(this);offline.setOrientation(LinearLayout.VERTICAL);offline.setGravity(Gravity.CENTER);offline.setPadding(28,20,28,20);offline.setBackgroundColor(Color.rgb(14,16,20));
        ImageView mark=new ImageView(this);mark.setImageResource(R.drawable.dekvoro_mark);mark.setContentDescription(null);
        int markSize=(int)(64*getResources().getDisplayMetrics().density+0.5f);offline.addView(mark,new LinearLayout.LayoutParams(markSize,markSize));
        TextView title=new TextView(this);title.setText(R.string.app_name);title.setTextSize(24);title.setTextColor(Color.WHITE);title.setGravity(Gravity.CENTER);offline.addView(title);
        TextView message=new TextView(this);message.setText("Waiting for your PC\nConnect USB and start the Windows companion.");message.setTextSize(15);message.setTextColor(Color.rgb(160,167,180));message.setGravity(Gravity.CENTER);message.setPadding(0,18,0,18);offline.addView(message);
        Button reconnect=new Button(this);reconnect.setText("Reconnect");reconnect.setOnClickListener(v->openDeck());offline.addView(reconnect);
        frame.addView(offline,new FrameLayout.LayoutParams(-1,-1));offline.setVisibility(View.GONE);setContentView(frame);setDeckImmersive(true);openDeck();
    }
    private boolean allowed(Uri u){return u!=null&&"http".equals(u.getScheme())&&"127.0.0.1".equals(u.getHost())&&u.getPort()==8767;}
    private void acceptIntent(Intent i){if(i==null)return;String p=i.getStringExtra("deck_token");if(p!=null&&TOKEN.matcher(p).matches()){pairing=p;getPreferences(MODE_PRIVATE).edit().putString("pairing",p).apply();}}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==PICK_ICON&&fileChoice!=null){
            Uri selected=result==RESULT_OK&&data!=null?data.getData():null;
            fileChoice.onReceiveValue(selected!=null&&"content".equals(selected.getScheme())?new Uri[]{selected}:null);
            fileChoice=null;
        }
    }
    @Override protected void onNewIntent(Intent i){super.onNewIntent(i);setIntent(i);acceptIntent(i);openDeck();}
    private void openDeck(){failed=false;web.loadUrl(BASE+(pairing.isEmpty()?"":"#token="+pairing));}
    private void showOffline(){failed=true;offline.setVisibility(View.VISIBLE);}
    private void setDeckImmersive(boolean value){immersive=value;getWindow().getDecorView().setSystemUiVisibility(value?(View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY|View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_LAYOUT_STABLE):0);}
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused)setDeckImmersive(immersive);}
    @Override public void onDestroy(){destroyed=true;if(fileChoice!=null){fileChoice.onReceiveValue(null);fileChoice=null;}handler.removeCallbacksAndMessages(null);web.removeJavascriptInterface("DeckApp");web.destroy();super.onDestroy();}
    private class Bridge {
        @JavascriptInterface public void haptic(){runOnUiThread(()->{Vibrator v=(Vibrator)getSystemService(Context.VIBRATOR_SERVICE);if(v!=null&&v.hasVibrator())v.vibrate(VibrationEffect.createOneShot(12,VibrationEffect.DEFAULT_AMPLITUDE));});}
        @JavascriptInterface public void keepAwake(boolean on){runOnUiThread(()->{if(on)getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);});}
        @JavascriptInterface public void toggleFullscreen(){runOnUiThread(()->setDeckImmersive(!immersive));}
    }
}
