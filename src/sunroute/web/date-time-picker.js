"use strict";
(function(root){
  const pad=n=>String(n).padStart(2,"0");
  const keyOf=d=>`${String(d.getUTCFullYear()).padStart(4,"0")}-${pad(d.getUTCMonth()+1)}-${pad(d.getUTCDate())}`;
  function dateAt(year,month,day){const d=new Date(0);d.setUTCFullYear(year,month,day);d.setUTCHours(0,0,0,0);return d;}
  const fromKey=key=>{const[y,m,d]=key.split("-").map(Number);return dateAt(y,m-1,d);};
  const todayHK=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,10);

  function parseClock(raw){
    if(typeof raw!=="string")return null;
    const s=raw.trim().replace(/[：.]/g,":");
    let h,m;
    if(/^\d{1,2}:\d{2}$/.test(s)){[h,m]=s.split(":").map(Number);}
    else if(/^\d{4}$/.test(s)){h=Number(s.slice(0,2));m=Number(s.slice(2,4));}
    else if(/^\d{1,2}$/.test(s)){h=Number(s);m=0;}
    else return null;
    if(!Number.isInteger(h)||!Number.isInteger(m)||h<0||h>23||m<0||m>59)return null;
    return `${pad(h)}:${pad(m)}`;
  }

  class DateTimePicker{
    constructor({language,translate}){
      this.language=language;this.t=translate;this.$=id=>document.getElementById(id);
      this.input=this.$("time");
      this.dateStepper=this.$("date-stepper");
      this.dateBtn=this.$("time-toggle");
      this.prevDayBtn=this.$("date-prev-day");
      this.nextDayBtn=this.$("date-next-day");
      this.datePanel=this.$("date-popover");
      this.clockPill=this.$("clock-pill");
      this.clockInput=this.$("time-clock-input");
      this.clockBtn=this.$("time-clock-toggle");
      this.clockPanel=this.$("clock-popover");
      this.buildClockList();

      // Inline ±1 day quick stepper (no popover needed)
      this.prevDayBtn.addEventListener("click",()=>this.stepDay(-1));
      this.nextDayBtn.addEventListener("click",()=>this.stepDay(1));

      // Flat single-layer calendar popover
      this.dateBtn.addEventListener("click",()=>this.datePanel.hidden?this.openDate():this.closeDate());
      this.$("calendar-prev").onclick=e=>this.moveMonth(e.shiftKey?-12:-1);
      this.$("calendar-next").onclick=e=>this.moveMonth(e.shiftKey?12:1);
      this.$("calendar-days").onclick=event=>{
        const button=event.target.closest("[data-date]");if(!button||button.disabled)return;
        this.commit(button.dataset.date,this.currentClock());
        this.closeDate(true);
      };
      this.$("calendar-days").onkeydown=event=>{
        const button=event.target.closest("[data-date]");if(!button)return;
        const d=fromKey(button.dataset.date),weekday=(d.getUTCDay()+6)%7;
        const shifts={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7,Home:-weekday,End:6-weekday};
        if(!Object.hasOwn(shifts,event.key)&&!["PageUp","PageDown"].includes(event.key))return;
        event.preventDefault();
        if(event.key.startsWith("Page")){
          const next=dateAt(d.getUTCFullYear(),d.getUTCMonth()+(event.key==="PageUp"?-1:1),1);
          next.setUTCDate(Math.min(d.getUTCDate(),dateAt(next.getUTCFullYear(),next.getUTCMonth()+1,0).getUTCDate()));
          d.setTime(next.getTime());
        }else d.setUTCDate(d.getUTCDate()+shifts[event.key]);
        if(d.getUTCFullYear()<1||d.getUTCFullYear()>9999)return;
        this.focusDate=keyOf(d);this.viewYear=d.getUTCFullYear();this.viewMonth=d.getUTCMonth();this.renderCalendar();this.focusDay();
      };

      // Clock popover & direct typing
      this.clockInput.addEventListener("focus",()=>{if(!this.clockInput.disabled&&!this.restoringClockFocus)this.openClock();});
      this.clockInput.addEventListener("click",()=>{if(!this.clockInput.disabled&&this.clockPanel.hidden)this.openClock();});
      this.clockBtn.addEventListener("pointerdown",event=>{
        event.preventDefault();
        if(this.clockInput.disabled)return;
        if(this.clockPanel.hidden){this.clockInput.focus({preventScroll:true});this.openClock();}
        else{this.commitTypedClock();this.closeClock(false);}
      });
      this.clockInput.addEventListener("keydown",event=>{
        if(event.key==="Enter"){
          event.preventDefault();
          this.commitTypedClock();
          this.closeClock(false);
          this.clockInput.blur();
        }else if(event.key==="ArrowDown"||event.key==="ArrowUp"){
          event.preventDefault();
          this.stepClock((event.shiftKey?1:15)*(event.key==="ArrowDown"?1:-1));
          this.renderClockList(true);
        }else if(event.key==="Escape"){
          event.preventDefault();
          this.clockInput.value=this.currentClock();
          this.closeClock(false);
          this.clockInput.blur();
        }
      });
      this.clockInput.addEventListener("blur",event=>{
        // Outside pointer actions commit synchronously below. A null target can
        // also mean a scrollbar or touch gesture, so it must not close the list.
        if(event.relatedTarget&&!this.clockPanel.contains(event.relatedTarget)){
          this.commitTypedClock();this.closeClock(false);
        }
      });
      this.$("clock-list").addEventListener("pointerdown",event=>{
        if(event.pointerType!=="touch"&&event.target.closest("[data-time]"))event.preventDefault();
      });
      this.$("clock-list").addEventListener("click",event=>{
        const btn=event.target.closest("[data-time]");if(!btn)return;
        this.commit(this.currentDate(),btn.dataset.time);
        this.closeClock(false);
        this.clockInput.blur();
      });

      // Global dismiss & reposition
      document.addEventListener("pointerdown",event=>{
        if(!this.datePanel.hidden&&!this.datePanel.contains(event.target)&&!this.dateStepper.contains(event.target))this.closeDate(false);
        if(!this.clockPanel.hidden&&!this.clockPanel.contains(event.target)&&!this.clockPill.contains(event.target)){
          this.commitTypedClock();
          this.closeClock(false);
        }
      });
      document.addEventListener("keydown",event=>{
        if(event.key==="Escape"){
          if(!this.datePanel.hidden){event.preventDefault();this.closeDate(true);}
          else if(!this.clockPanel.hidden){event.preventDefault();this.clockInput.value=this.currentClock();this.closeClock(false);}
        }
      });
      window.addEventListener("resize",()=>this.positionAll());
      document.addEventListener("scroll",event=>{
        if(!this.datePanel.contains(event.target)&&!this.clockPanel.contains(event.target))this.positionAll();
      },true);
      this.input.addEventListener("change",()=>this.sync());
      this.sync();
    }

    currentDate(){return this.input.value?this.input.value.slice(0,10):todayHK();}
    currentClock(){return this.input.value?this.input.value.slice(11,16):"10:00";}

    stepDay(delta){
      if(this.dateBtn.disabled)return;
      const d=fromKey(this.currentDate());
      d.setUTCDate(d.getUTCDate()+delta);
      if(d.getUTCFullYear()<1||d.getUTCFullYear()>9999)return;
      this.commit(keyOf(d),parseClock(this.clockInput.value)||this.currentClock());
      if(!this.datePanel.hidden){
        this.date=keyOf(d);this.focusDate=this.date;this.setViewFromDate();this.renderCalendar();
      }
    }

    commit(date,clock){
      const normalized=parseClock(clock);
      if(!normalized||typeof date!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(date))return false;
      const parsed=fromKey(date);
      if(parsed.getUTCFullYear()<1||parsed.getUTCFullYear()>9999||keyOf(parsed)!==date)return false;
      const value=`${date}T${normalized}`,changed=value!==this.input.value;
      this.input.value=value;
      // Explicit selections override focused drafts. sync() alone intentionally
      // preserves an input being typed into, which previously left the OLD text
      // behind and let blur commit it over the selected time.
      this.clockInput.value=normalized;
      this.sync();
      if(changed)this.input.dispatchEvent(new Event("change",{bubbles:true}));
      return true;
    }

    stepClock(delta){
      const [h,m]=(parseClock(this.clockInput.value)||this.currentClock()).split(":").map(Number);
      const total=(h*60+m+delta+1440)%1440;
      this.commit(this.currentDate(),`${pad(Math.floor(total/60))}:${pad(total%60)}`);
    }

    commitTypedClock(){
      const parsed=parseClock(this.clockInput.value);
      if(parsed)return this.commit(this.currentDate(),parsed);
      this.clockInput.value=this.currentClock();return false;
    }

    buildClockList(){
      const list=this.$("clock-list");list.replaceChildren();
      for(let mins=0;mins<1440;mins+=15){
        const val=`${pad(Math.floor(mins/60))}:${pad(mins%60)}`;
        const btn=document.createElement("button");
        btn.type="button";btn.className="clock-option";btn.dataset.time=val;
        btn.tabIndex=-1;
        btn.setAttribute("role","option");btn.setAttribute("aria-selected","false");
        btn.innerHTML=`<span>${val}</span><svg class="clock-check" viewBox="0 0 16 16" aria-hidden="true"><path d="m3.5 8.5 3 3 6-6.5"/></svg>`;
        list.append(btn);
      }
    }

    format(date,options){return new Intl.DateTimeFormat(this.language(),{...options,timeZone:"UTC"}).format(date);}

    sync(){
      const value=this.input.value;
      const disabled=this.dateBtn.disabled;
      this.prevDayBtn.disabled=disabled;
      this.nextDayBtn.disabled=disabled;
      this.dateStepper.classList.toggle("is-disabled",disabled);
      this.clockInput.disabled=disabled;
      this.clockBtn.disabled=disabled;
      this.clockPill.classList.toggle("is-disabled",disabled);
      this.$("time-date-value").textContent=value?this.format(fromKey(value.slice(0,10)),{month:"short",day:"numeric",weekday:"short"}):this.t("chooseDateTime");
      if(document.activeElement!==this.clockInput){
        this.clockInput.value=value?value.slice(11,16):"";
      }
      this.dateBtn.setAttribute("aria-label",`${this.t("time")}: ${this.$("time-date-value").textContent}`);
      this.clockInput.setAttribute("aria-label",this.t("pickerTime"));
      const labels={"calendar-prev":"previousMonth","calendar-next":"nextMonth","calendar-days":"chooseDateTime","clock-list":"pickerTime","date-prev-day":"previousDay","date-next-day":"nextDay"};
      for(const[id,key]of Object.entries(labels)){
        const el=this.$(id);if(el)el.setAttribute("aria-label",this.t(key));
      }
      if(!this.datePanel.hidden)this.renderCalendar();
      if(!this.clockPanel.hidden)this.renderClockList(false);
    }

    setViewFromDate(){const d=fromKey(this.date);this.viewYear=d.getUTCFullYear();this.viewMonth=d.getUTCMonth();}

    openDate(){
      if(!this.clockPanel.hidden)this.commitTypedClock();
      this.closeClock(false);
      this.date=this.currentDate();this.focusDate=this.date;this.setViewFromDate();
      this.datePanel.hidden=false;this.dateBtn.setAttribute("aria-expanded","true");
      this.dateStepper.classList.add("is-open");
      this.renderCalendar();this.positionPanel(this.datePanel,this.dateStepper,"left");this.focusDay();
    }

    closeDate(restoreFocus=true){
      if(this.datePanel.hidden)return;
      this.datePanel.hidden=true;this.dateBtn.setAttribute("aria-expanded","false");
      this.dateStepper.classList.remove("is-open");
      if(restoreFocus)this.dateBtn.focus({preventScroll:true});
    }

    openClock(){
      this.closeDate(false);
      this.clockPanel.hidden=false;
      this.clockInput.setAttribute("aria-expanded","true");
      this.clockPill.classList.add("is-open");
      this.renderClockList(true);
      this.positionPanel(this.clockPanel,this.clockPill,"right");
    }

    closeClock(restoreFocus=false){
      if(this.clockPanel.hidden)return;
      this.clockPanel.hidden=true;
      this.clockInput.setAttribute("aria-expanded","false");
      this.clockPill.classList.remove("is-open");
      if(restoreFocus){
        this.restoringClockFocus=true;this.clockInput.focus({preventScroll:true});this.restoringClockFocus=false;
      }
    }

    positionAll(){
      if(!this.datePanel.hidden)this.positionPanel(this.datePanel,this.dateStepper,"left");
      if(!this.clockPanel.hidden)this.positionPanel(this.clockPanel,this.clockPill,"right");
    }

    positionPanel(panel,anchor,align){
      const rect=anchor.getBoundingClientRect(),width=panel.offsetWidth,height=panel.offsetHeight;
      const vw=document.documentElement.clientWidth,vh=window.visualViewport?.height||window.innerHeight;
      const below=rect.bottom+6,above=rect.top-height-6;
      const top=below+height<=vh-12?below:above>=12?above:Math.max(12,(vh-height)/2);
      const desiredLeft=align==="right"?rect.right-width:rect.left;
      panel.style.left=Math.max(12,Math.min(desiredLeft,vw-width-12))+"px";
      panel.style.top=top+"px";
    }

    moveMonth(delta){
      const d=dateAt(this.viewYear,this.viewMonth+delta,1);if(d.getUTCFullYear()<1||d.getUTCFullYear()>9999)return;
      this.viewYear=d.getUTCFullYear();this.viewMonth=d.getUTCMonth();this.renderCalendar();
    }

    focusDay(){this.$("calendar-days").querySelector('[tabindex="0"]')?.focus({preventScroll:true});}

    renderCalendar(){
      this.$("calendar-month-label").textContent=this.format(dateAt(this.viewYear,this.viewMonth,1),{year:"numeric",month:"short"});
      this.$("calendar-prev").disabled=this.viewYear===1&&this.viewMonth===0;
      this.$("calendar-next").disabled=this.viewYear===9999&&this.viewMonth===11;
      const weekdays=this.$("calendar-weekdays");weekdays.replaceChildren();
      for(let i=0;i<7;i++){const el=document.createElement("span");el.textContent=this.format(dateAt(2026,10,23+i),{weekday:"narrow"});weekdays.append(el);}
      const start=dateAt(this.viewYear,this.viewMonth,1),offset=(start.getUTCDay()+6)%7;
      const cells=42;
      start.setUTCDate(1-offset);
      const grid=this.$("calendar-days");grid.replaceChildren();
      let focusKey=this.focusDate;
      const focus=fromKey(focusKey);
      if(focus.getUTCMonth()!==this.viewMonth||focus.getUTCFullYear()!==this.viewYear)focusKey=keyOf(dateAt(this.viewYear,this.viewMonth,1));
      const today=todayHK();
      for(let i=0;i<cells;i++){
        if(i%7===0){const row=document.createElement("div");row.setAttribute("role","row");grid.append(row);}
        const d=dateAt(start.getUTCFullYear(),start.getUTCMonth(),start.getUTCDate()+i),key=keyOf(d),button=document.createElement("button");
        button.type="button";button.dataset.date=key;button.textContent=String(d.getUTCDate());button.setAttribute("role","gridcell");button.setAttribute("aria-label",this.format(d,{dateStyle:"full"}));
        button.setAttribute("aria-selected",String(key===this.date));button.tabIndex=key===focusKey?0:-1;
        button.className="calendar-day"+(d.getUTCMonth()!==this.viewMonth?" outside-month":"")+(key===this.date?" selected":"")+(key===today?" today":"");
        if(key===today)button.setAttribute("aria-current","date");
        button.disabled=d.getUTCFullYear()<1||d.getUTCFullYear()>9999;grid.lastElementChild.append(button);
      }
      this.positionPanel(this.datePanel,this.dateStepper,"left");
    }

    renderClockList(scrollIntoView=false){
      const current=this.currentClock(),list=this.$("clock-list");
      const [ch,cm]=current.split(":").map(Number);
      const currentMins=ch*60+cm;
      let nearestEl=null,nearestDiff=Infinity;
      for(const item of list.children){
        const val=item.dataset.time,selected=val===current;
        item.classList.toggle("selected",selected);
        item.setAttribute("aria-selected",String(selected));
        const [ih,im]=val.split(":").map(Number),diff=Math.abs(ih*60+im-currentMins);
        if(diff<nearestDiff){nearestDiff=diff;nearestEl=item;}
      }
      if(scrollIntoView&&nearestEl){
        requestAnimationFrame(()=>{
          const targetTop=nearestEl.offsetTop-(list.clientHeight-nearestEl.offsetHeight)/2;
          list.scrollTop=Math.max(0,targetTop);
        });
      }
    }
  }
  if(typeof module!=="undefined"&&module.exports)module.exports=DateTimePicker;
  else root.SunrouteDateTimePicker=DateTimePicker;
})(typeof globalThis!=="undefined"?globalThis:this);
