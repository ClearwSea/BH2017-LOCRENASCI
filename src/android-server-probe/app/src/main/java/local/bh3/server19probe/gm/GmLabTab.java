package local.bh3.server19probe.gm;

import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONObject;

final class GmLabTab {
    private static final String[] LIFE={"normal","true","fake"};
    private static final String[] SHIELD={"none","normal","true","fake"};
    private static final String[][] LABELS={
        {"原地待命","正常行动"},{"普通","真无敌","假无敌"},{"无盾","普通","真无敌","假无敌"}
    };
    private static final String[] FIELDS={"假人行动","假人生命","假人护盾"};

    final LinearLayout view;
    private final GmUi ui;
    private final GmCommands commands;
    private final TextView status, enter, sp;
    private final TextView[] choices=new TextView[3];
    private final int[] settings=new int[3];

    GmLabTab(GmUi ui,GmCommands commands,Runnable collapse) {
        this.ui=ui;
        this.commands=commands;
        view=ui.row();
        ui.pad(view,10);
        LinearLayout left=ui.card(12), right=ui.card(12);
        ui.weight(view,left,1);
        ui.gap(view,8);
        ui.weight(view,right,1);
        ui.add(left,ui.title("虚拟训练场"),-1,22);
        status=ui.label("",11,GmUi.DIM);
        ui.add(left,status,-1,24);
        ui.spring(left);
        enter=ui.button("进入训练场",()->commands.send(
            GmCommands.command("battle_open","ai",false,"invincible",false,"shield","none"),
            reply->collapse.run()));
        sp=ui.button("补满当前角色 SP",()->commands.send(
            GmCommands.command("battle_fill_sp"),reply->ui.toast("已请求补满当前角色 SP")));
        ui.add(left,enter,-1,32);
        ui.gap(left,8);
        ui.add(left,sp,-1,32);
        ui.add(right,ui.title("假人设置"),-1,22);
        for(int i=0;i<choices.length;i++) {
            final int field=i;
            LinearLayout row=ui.row();
            ui.add(right,row,-1,37);
            ui.add(row,ui.label(FIELDS[i],13,GmUi.TEXT),-2,-1);
            ui.spring(row);
            choices[i]=ui.choice(FIELDS[i],LABELS[i],0,index->update(field,index));
            ui.add(row,choices[i],-2,30);
        }
        enabled(false,false);
    }

    void refresh() {
        commands.send(GmCommands.command("battle_state"),reply->bindState(reply.optJSONObject("battle")),
            message->unavailable("GM 操作不存在".equals(message)?"当前版本暂未开放训练场":message));
    }

    void bindState(JSONObject battle) {
        if(battle==null) { unavailable("当前版本暂未开放训练场"); return; }
        boolean active=battle.optBoolean("active");
        enabled(true,active);
        status.setText(active?"训练场进行中":"");
        JSONObject current=battle.optJSONObject("settings");
        if(current!=null) {
            settings[0]=current.optBoolean("ai")?1:0;
            settings[1]=indexOf(LIFE,current.optString("life"));
            settings[2]=indexOf(SHIELD,current.optString("shield"));
            bind();
        }
    }

    private void update(int field,int index) {
        int[] next=settings.clone();
        next[field]=index;
        bind();
        commands.send(GmCommands.command("battle_set","ai",next[0]==1,
            "life",LIFE[next[1]],"shield",SHIELD[next[2]]),reply->{
                System.arraycopy(next,0,settings,0,next.length);
                bind();
                ui.toast("假人将刷新，生命与护盾会重置");
            });
    }

    private static int indexOf(String[] values,String value) {
        for(int i=0;i<values.length;i++) if(values[i].equals(value)) return i;
        return 0;
    }

    private void bind() {
        for(int i=0;i<choices.length;i++) ui.setChoice(choices[i],FIELDS[i],LABELS[i][settings[i]]);
    }

    private void enabled(boolean available,boolean active) {
        ui.enabled(enter,available&&!active);
        ui.enabled(sp,active);
        for(TextView choice:choices) ui.enabled(choice,active);
    }

    private void unavailable(String message) {
        enabled(false,false);
        status.setText(message);
    }
}
