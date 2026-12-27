"""Local, decorative vector artwork. No vault contents are used as visual inputs."""
import math
from pathlib import Path
from PySide6.QtWidgets import QWidget, QFrame
from PySide6.QtGui import (QPainter, QColor, QPen, QBrush, QPainterPath, QFont,
                           QLinearGradient, QPixmap, QPolygonF)
from PySide6.QtCore import Qt, QPointF, QRectF


def mix(gradient,*colors):
    for i,color in enumerate(colors):
        gradient.setColorAt(i/(len(colors)-1),QColor(color))
    return QBrush(gradient)


def stroke(p,color,width=1):
    p.setPen(QPen(QColor(color),width,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))


def line(p,x1,y1,x2,y2):
    p.drawLine(QPointF(x1,y1),QPointF(x2,y2))


def lettering(p,text,x,y,color,size=12,spacing=1,bold=False):
    f=QFont("Consolas")
    f.setLetterSpacing(QFont.AbsoluteSpacing,spacing)
    f.setPixelSize(size)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(x-180,y-20,360,40),Qt.AlignCenter,text)


def poly(p,coords,brush):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(brush) if isinstance(brush,str) else brush)
    p.drawPolygon(QPolygonF([QPointF(x,y) for x,y in coords]))


def state_matrix(p):
    p.translate(225,307)
    for i in range(-8,9):
        stroke(p,"#28ffffff",.85)
        line(p,-320,i*46-174,320,i*46+174)
        line(p,-320,i*46+174,320,i*46-174)
    for angle in (0,180):
        p.save()
        p.rotate(angle)
        for i in range(5):
            stroke(p,"#8bf4f4ff",1)
            x,y=-245,-33+14*i
            line(p,x,y,x+61,y-33)
            line(p,x+61,y-33,x+138,y+8)
            p.setBrush(QColor("#bcbafa"))
            p.drawEllipse(QPointF(x+61,y-33),2.5,2.5)
        p.restore()
    for lift,opacity in [(90,50),(66,95)]:
        p.save()
        p.setOpacity(opacity/255)
        p.translate(0,lift)
        poly(p,[(0,-92),(170,0),(0,92),(-170,0)],"#b5b6ff")
        stroke(p,"#f1f4ff",1.6)
        for i in range(5):
            line(p,-170+42.5*i,-23*i,42.5*i,92-23*i)
            line(p,170-42.5*i,-23*i,-42.5*i,92-23*i)
        p.restore()
    lettering(p,"AES   /   4 × 4 BYTES",0,290,"#f2f1ff",12,1)
    values="39 02 DC 19 AB 84 31 7F 55 C3 E0 96 08 BF 46 2D".split()
    for depth in range(7):
        for i in range(4):
            j=depth-i
            if not 0<=j<4:
                continue
            p.save()
            high = (i,j)==(1,1)
            x,y=(i-j)*44,(i+j-3)*24-10
            p.translate(x,y)
            if high:
                stroke(p,"#dddfff",1.4)
                for a,b in [(-40,0),(40,0),(0,22)]:
                    for s in range(8):
                        line(p,a,b-8-s*11,a,b-13-s*11)
                p.translate(0,-116)
            left,right,top,top2=("#159783","#1cc6ad","#b3ffdf","#4df7d5") if high else (
                "#6152d6","#8075f2","#fbfbff","#c1bdff") if i%2==0 else (
                "#4639b4","#6459e0","#d9dbff","#a69eff")
            poly(p,[(-41,0),(0,22),(0,56),(-41,34)],mix(QLinearGradient(0,0,0,55),left,"#2330af" if not high else "#148c85"))
            poly(p,[(41,0),(0,22),(0,56),(41,34)],mix(QLinearGradient(0,0,0,55),right,left))
            poly(p,[(-41,0),(0,-22),(41,0),(0,22)],mix(QLinearGradient(-20,-20,25,20),top,top2))
            stroke(p,"#bbffffff",1.25)
            line(p,-40,0,0,22)
            line(p,0,22,40,0)
            p.shear(0,.54)
            p.scale(1,.9)
            lettering(p,values[i+4*j],0,-1,"#07695f" if high else "#382e93",17,.3,True)
            p.restore()


def fingerprint(p):
    p.translate(490,330)
    p.rotate(-24)
    for n in range(63):
        r=22+n*9.8
        path=QPainterPath()
        for i in range(241):
            t = i*math.tau/240
            v=r*(1+.095*math.cos(3*t+.6)+.03*math.sin(5*t))
            x = v*math.cos(t)+38*math.sin(r/85)
            y = v*math.sin(t)*1.19
            if i==0 or (i+n*11)%101 in (1,2,3,4):
                path.moveTo(x,y)
            else:
                path.lineTo(x,y)
        pen=QPen(mix(QLinearGradient(-510,0,510,0),"#1a3e78","#649cfa","#2853b0","#56c1fe","#113c88"),3.8 if n%7 else 2.0)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setOpacity(.77 if n<46 else .62)
        p.drawPath(path)
    p.setOpacity(1)


class DialLogin(QFrame):
    """Keep a circular dial and a readable form even on a wide screen."""
    def __init__(self):
        super().__init__()
        self.setObjectName("white")
        self.art = Cover(0)
        self.art.setParent(self)
        self.card = QFrame(self)
        self.card.setObjectName("login")

    def resizeEvent(self,event):
        w,h = self.width(), self.height()
        split = min(round(h*2/3),w-460)
        self.art.setGeometry(0,0,split,h)
        cw,ch = min(556,w-split),min(704,h)
        self.card.setGeometry(split+(w-split-cw)//2,(h-ch)//2,cw,ch)
        super().resizeEvent(event)


class Cover(QWidget):
    def __init__(self,theme):
        super().__init__()
        self.theme=theme
        if theme==0:
            self.dial = QPixmap(str(Path(__file__).with_name("dial-flat.png")))
            if self.dial.isNull():
                raise RuntimeError("Missing dial-flat.png")

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w,h=self.width(),self.height()
        if self.theme==0:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            image=self.dial
            height=round(w*image.height()/image.width())
            y=(h-height)//2
            p.drawPixmap(0,y,w,height,image)
            # Extend the two edge strips in unusually tall portrait windows.
            if y>0:
                p.drawPixmap(0,0,w,y,image,0,0,image.width(),1)
            if y+height<h:
                p.drawPixmap(0,y+height,w,h-y-height,image,0,image.height()-1,image.width(),1)
            p.end()
            return
        elif self.theme==1:
            bg=mix(QLinearGradient(0,0,w,h),"#9688ff","#6252dc","#322585")
        else:
            bg=mix(QLinearGradient(0,0,w,h),"#0b1834","#102959","#081432")
        p.fillRect(self.rect(),bg)
        width=980 if self.theme==2 else 450
        s = (max if self.theme==2 else min)(w/width,h/650)
        p.translate((w-width*s)/2,(h-650*s)/2)
        p.scale(s,s)
        (state_matrix if self.theme==1 else fingerprint)(p)
        p.end()

