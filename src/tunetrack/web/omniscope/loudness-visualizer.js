export class LoudnessVisualizer {
    constructor() {
        this.history = []; 
        
        // Viewport State
        this.zoom = 1; 
        this.scrollOffset = 0; 
        this.autoScroll = true; 
        
        // Track High Water Mark for TP
        // We initialize this to our threshold so we only track peaks that violate it
        this.runningTpMax = -0.99; 

        // Interaction State
        this.isDragging = false;
        this.lastMouseX = 0;
        
        // Constants
        this.MIN_ZOOM = 0.001; 
        this.MAX_ZOOM = 20;
        
        // Tolerance threshold for "Violation"
        // -0.99 prevents markers appearing for signals effectively limiting at -1.0
        this.TP_THRESHOLD = -0.99; 
    }

    reset() {
        this.history = [];
        this.zoom = 1;
        this.scrollOffset = 0;
        this.autoScroll = true;
        this.runningTpMax = this.TP_THRESHOLD;
    }

    resetView() {
        this.zoom = 1;
        this.scrollOffset = 0;
        this.autoScroll = true;
    }

    update(loudnessData, currentTime) {
        if (loudnessData && loudnessData.momentary > -100) {
            const tp = loudnessData.truePeak;
            let isMax = false;

            // Check if this peak exceeds threshold AND is a new (or tied) max
            // Changed from -1.0 to -0.99 to add tolerance
            if (tp > this.TP_THRESHOLD) {
                if (tp >= this.runningTpMax) {
                    this.runningTpMax = tp;
                    isMax = true;
                }
            }

            this.history.push({
                m: loudnessData.momentary,
                s: loudnessData.shortTerm,
                tp: tp,
                time: currentTime,
                isMax: isMax 
            });
        }
    }

    handleWheel(e) {
        e.preventDefault();
        
        const rect = e.target.getBoundingClientRect();
        const mouseX = e.clientX - rect.left;
        const viewWidthPoints = e.target.width / this.zoom;

        const anchorDataIndex = (mouseX / this.zoom) + this.scrollOffset;

        const zoomSensitivity = 0.001;
        const delta = -e.deltaY * zoomSensitivity;
        this.zoom *= (1 + delta);
        this.zoom = Math.max(this.MIN_ZOOM, Math.min(this.MAX_ZOOM, this.zoom));

        this.scrollOffset = anchorDataIndex - (mouseX / this.zoom);

        const newViewWidthPoints = e.target.width / this.zoom;

        if (this.history.length < newViewWidthPoints) {
            this.scrollOffset = -(newViewWidthPoints - this.history.length) / 2;
            this.autoScroll = true; 
        } else {
            const maxOffset = this.history.length - newViewWidthPoints;
            this.scrollOffset = Math.max(0, Math.min(this.scrollOffset, maxOffset));
            this.autoScroll = false;
        }
    }

    handleMouseDown(e) {
        this.isDragging = true;
        this.dragLastX = e.clientX;
        this.autoScroll = false; 
    }

    handleMouseMove(e) {
        if (!this.isDragging) return;
        
        const deltaPixels = e.clientX - this.dragLastX;
        this.dragLastX = e.clientX;
        
        this.scrollOffset -= (deltaPixels / this.zoom);
        const viewWidthPoints = e.target.width / this.zoom; 
        this.constrainScroll(viewWidthPoints);
    }

    handleMouseUp() {
        this.isDragging = false;
        const canvas = document.getElementById('visualizer');
        if (canvas) {
            const width = canvas.width / window.devicePixelRatio;
            const viewWidthPoints = width / this.zoom;
            if (this.history.length - (this.scrollOffset + viewWidthPoints) < (10 / this.zoom)) {
                this.autoScroll = true;
            }
        }
    }

    constrainScroll(viewWidthPoints) {
        if (this.history.length < viewWidthPoints) {
             this.scrollOffset = -(viewWidthPoints - this.history.length) / 2;
        } else {
             const maxOffset = this.history.length - viewWidthPoints;
             this.scrollOffset = Math.max(0, Math.min(this.scrollOffset, maxOffset));
        }
    }

    draw(ctx, width, height, loudnessData, mousePos, colors) {
        const viewWidthPoints = width / this.zoom;
        
        if (this.autoScroll) {
            if (this.history.length > viewWidthPoints) {
                this.scrollOffset = this.history.length - viewWidthPoints;
            } else {
                this.scrollOffset = 0;
            }
        }

        // Clear BG
        ctx.fillStyle = '#111';
        ctx.fillRect(0, 0, width, height);

        // Draw Grid
        this.drawYAxis(ctx, width, height, colors);

        if (this.history.length < 2) return;

        const startIdx = Math.floor(this.scrollOffset);
        const endIdx = Math.ceil(this.scrollOffset + viewWidthPoints);
        
        const safeStart = Math.max(0, startIdx);
        const safeEnd = Math.min(this.history.length, endIdx);

        // Draw Time Axis
        this.drawTimeAxis(ctx, width, height, safeStart, safeEnd);

        // Render Short Term
        ctx.strokeStyle = colors?.shortTerm || '#00ff88'; 
        ctx.lineWidth = 2;
        ctx.beginPath();
        this.drawRange(ctx, height, safeStart, safeEnd, 's', colors);
        ctx.stroke();

        // Render Momentary
        const momentaryColor = colors?.momentary || '#00aaff';
        ctx.strokeStyle = momentaryColor.includes('rgb') ? momentaryColor : `${momentaryColor}80`; // Add transparency
        ctx.lineWidth = 1;
        ctx.beginPath();
        this.drawRange(ctx, height, safeStart, safeEnd, 'm', colors);
        ctx.stroke();

        // Draw TP Markers
        this.drawTruePeakMarkers(ctx, height, safeStart, safeEnd);

        this.drawScrollbar(ctx, width, height, viewWidthPoints);

        if (loudnessData) {
            // Draw Integrated Line
            if (loudnessData.integrated > -100) {
                const minLufs = -36;
                const maxLufs = 0;
                const range = maxLufs - minLufs;
                const y = this.valToY(loudnessData.integrated, height, minLufs, range);
                
                ctx.strokeStyle = colors?.integrated || '#ffffff';
                ctx.setLineDash([4, 4]);
                ctx.lineWidth = 1;
                ctx.beginPath();
                ctx.moveTo(0, y);
                ctx.lineTo(width, y);
                ctx.stroke();
                ctx.setLineDash([]);
                
                ctx.fillStyle = colors?.integrated || '#ffffff';
                ctx.textAlign = 'right';
                ctx.font = '10px Space Mono';
                ctx.fillText(`I: ${loudnessData.integrated.toFixed(1)}`, width - 10, y - 5);
            }

            this.drawLegend(ctx, loudnessData, colors);
        }

        if (mousePos) {
            this.drawTooltip(ctx, mousePos, width, height, colors);
        }
    }

    drawRange(ctx, height, startIdx, endIdx, type, colors) {
        const minLufs = -36;
        const maxLufs = 0;
        const range = maxLufs - minLufs;
        
        if (this.zoom < 0.5) { 
            const startScreenX = (startIdx - this.scrollOffset) * this.zoom;
            const endScreenX = (endIdx - this.scrollOffset) * this.zoom;
            
            for (let x = Math.floor(startScreenX); x <= Math.ceil(endScreenX); x++) {
                const idxStart = Math.floor((x / this.zoom) + this.scrollOffset);
                const idxEnd = Math.floor(((x + 1) / this.zoom) + this.scrollOffset);
                
                if (idxStart >= this.history.length) break;
                if (idxEnd < 0) continue;

                let maxVal = -100;
                let found = false;
                for (let k = Math.max(0, idxStart); k < Math.min(this.history.length, idxEnd); k++) {
                    const val = this.history[k][type];
                    if (val > maxVal) maxVal = val;
                    found = true;
                }

                if (found) {
                    const y = this.valToY(maxVal, height, minLufs, range);
                    if (x === Math.floor(startScreenX)) ctx.moveTo(x, y);
                    else ctx.lineTo(x, y);
                }
            }
        } else {
            for (let i = startIdx; i < endIdx; i++) {
                const point = this.history[i];
                if (!point) continue;

                const val = point[type];
                const x = (i - this.scrollOffset) * this.zoom;
                const y = this.valToY(val, height, minLufs, range);

                if (i === startIdx) ctx.moveTo(x, y);
                else ctx.lineTo(x, y);
                
                if (this.zoom > 5) {
                    const cShort = colors?.shortTerm || '#00ff88';
                    const cMom = colors?.momentary || '#00aaff';
                    ctx.fillStyle = type === 's' ? cShort : cMom;
                    ctx.fillRect(x - 2, y - 2, 4, 4);
                }
            }
        }
    }
    
    drawTimeAxis(ctx, width, height, startIdx, endIdx) {
        const startPoint = this.history[startIdx];
        const endPoint = this.history[endIdx - 1]; 
        if (!startPoint || !endPoint) return;

        const startTime = startPoint.time;
        const endTime = endPoint.time;
        const duration = endTime - startTime;
        if (duration <= 0) return;

        const pixelsPerSecond = width / duration;
        let stepSeconds = 100 / pixelsPerSecond;
        
        const niceSteps = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
        stepSeconds = niceSteps.find(s => s >= stepSeconds) || 600;

        ctx.fillStyle = '#666';
        ctx.font = '10px Space Mono';
        ctx.textAlign = 'center';
        ctx.strokeStyle = '#333';
        ctx.lineWidth = 1;

        let nextTargetTime = Math.ceil(startTime / stepSeconds) * stepSeconds;
        
        for (let i = startIdx; i < endIdx; i++) {
            const point = this.history[i];
            
            if (point.time >= nextTargetTime) {
                const x = (i - this.scrollOffset) * this.zoom;
                
                ctx.beginPath();
                ctx.moveTo(x, 0);
                ctx.lineTo(x, height);
                ctx.stroke();
                
                const label = this.formatTime(nextTargetTime);
                ctx.fillText(label, x, height - 20);
                
                nextTargetTime += stepSeconds;
            }
        }
    }
    
    formatTime(seconds) {
        const mins = Math.floor(seconds / 60);
        const secs = Math.floor(seconds % 60);
        return `${mins}:${secs.toString().padStart(2, '0')}`;
    }

    drawScrollbar(ctx, width, height, viewWidthPoints) {
        if (this.history.length === 0) return;

        const barHeight = 6;
        const barY = height - barHeight - 2;
        
        ctx.fillStyle = '#222';
        ctx.fillRect(10, barY, width - 20, barHeight);
        
        const totalPoints = Math.max(this.history.length, viewWidthPoints);
        const visibleRatio = Math.min(1, viewWidthPoints / totalPoints);
        const startRatio = this.scrollOffset / totalPoints;
        
        const handleWidth = Math.max(20, visibleRatio * (width - 20));
        const handleX = 10 + (startRatio * (width - 20));
        
        ctx.fillStyle = '#666';
        if (this.isDragging) ctx.fillStyle = '#888';
        if (this.autoScroll) ctx.fillStyle = '#00ff88';
        
        ctx.fillRect(handleX, barY, handleWidth, barHeight);
    }

    valToY(val, height, min, range) {
        let norm = (val - min) / range;
        norm = Math.max(0, Math.min(1, norm));
        return height - (norm * height);
    }

    drawYAxis(ctx, width, height, colors) {
        const minLufs = -36;
        const maxLufs = 0;
        const range = maxLufs - minLufs;
        const getY = (val) => height - (((val - minLufs) / range) * height);

        const targetY = getY(-14);
        ctx.strokeStyle = colors?.target || '#ff0055';
        ctx.setLineDash([5, 5]);
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(0, targetY);
        ctx.lineTo(width, targetY);
        ctx.stroke();
        
        ctx.fillStyle = colors?.target || '#ff0055';
        ctx.textAlign = 'right';
        ctx.font = '10px Space Mono';
        ctx.fillText('-14 LUFS', width - 10, targetY - 5);
        
        ctx.strokeStyle = '#222';
        ctx.fillStyle = '#666';
        ctx.setLineDash([]);
        
        [-6, -18, -24, -30].forEach(level => {
            const y = getY(level);
            ctx.beginPath();
            ctx.moveTo(0, y);
            ctx.lineTo(width, y);
            ctx.stroke();
            ctx.fillText(level, width - 10, y - 2);
        });
    }

    drawLegend(ctx, loudnessData, colors) {
        const startY = 50; 
        
        ctx.fillStyle = 'rgba(0,0,0,0.8)';
        ctx.fillRect(10, startY, 210, 95);
        
        ctx.textAlign = 'left';
        ctx.font = '12px Space Mono';
        
        ctx.fillStyle = colors?.momentary || '#00aaff';
        const mVal = loudnessData.momentary <= -100 ? '-∞' : loudnessData.momentary.toFixed(1);
        const mMax = (loudnessData.momentaryMax === undefined || loudnessData.momentaryMax <= -100) ? '-∞' : loudnessData.momentaryMax.toFixed(1);
        ctx.fillText(`M: ${mVal} (Max: ${mMax})`, 20, startY + 20);
        
        ctx.fillStyle = colors?.shortTerm || '#00ff88';
        const sVal = loudnessData.shortTerm <= -100 ? '-∞' : loudnessData.shortTerm.toFixed(1);
        const sMax = (loudnessData.shortTermMax === undefined || loudnessData.shortTermMax <= -100) ? '-∞' : loudnessData.shortTermMax.toFixed(1);
        ctx.fillText(`S: ${sVal} (Max: ${sMax})`, 20, startY + 40);

        ctx.fillStyle = colors?.integrated || '#ffffff';
        const iVal = loudnessData.integrated <= -100 ? '-∞' : loudnessData.integrated.toFixed(1);
        ctx.fillText(`I: ${iVal} LUFS`, 20, startY + 60);

        const tpVal = loudnessData.truePeak <= -100 ? '-∞' : loudnessData.truePeak.toFixed(1);
        const tpMax = (loudnessData.truePeakMax === undefined || loudnessData.truePeakMax <= -100) ? '-∞' : loudnessData.truePeakMax.toFixed(1);
        
        // Consistent colors with the markers:
        if (loudnessData.truePeak > 0) {
            ctx.fillStyle = '#ff3333'; 
        } else if (loudnessData.truePeak > this.TP_THRESHOLD) { // -0.99
            ctx.fillStyle = '#ffaa00'; 
        } else {
            ctx.fillStyle = '#cccccc'; 
        }

        ctx.fillText(`TP: ${tpVal} dB (Max: ${tpMax})`, 20, startY + 80);
        
        ctx.font = '10px Space Mono';
        ctx.fillStyle = this.autoScroll ? '#00ff88' : '#ffaa00';
        ctx.textAlign = 'right';
        ctx.fillText(this.autoScroll ? 'LIVE' : 'PAUSED', ctx.canvas.width - 20, 20);
    }

    drawTooltip(ctx, mousePos, width, height, colors) {
        const index = Math.floor((mousePos.x / this.zoom) + this.scrollOffset);

        if (index >= 0 && index < this.history.length) {
            const point = this.history[index];
            const x = mousePos.x;
            
            ctx.strokeStyle = 'rgba(255, 255, 255, 0.5)';
            ctx.lineWidth = 1;
            ctx.setLineDash([2, 2]);
            ctx.beginPath();
            ctx.moveTo(x, 0);
            ctx.lineTo(x, height);
            ctx.stroke();
            ctx.setLineDash([]);

            const timeStr = this.formatTime(point.time);
            const mStr = `M: ${point.m.toFixed(1)} LUFS`;
            const sStr = `S: ${point.s.toFixed(1)} LUFS`;
            const tpStr = `TP: ${point.tp.toFixed(1)} dB`;

            ctx.font = '11px Space Mono';
            const padding = 8;
            const lineHeight = 16;
            const boxWidth = 120;
            const boxHeight = 4 * lineHeight + padding * 2;

            let bx = x + 10;
            let by = mousePos.y + 10;
            
            if (bx + boxWidth > width) bx = x - boxWidth - 10;
            if (by + boxHeight > height) by = height - boxHeight - 10;

            ctx.fillStyle = 'rgba(15, 15, 15, 0.95)';
            ctx.strokeStyle = '#444';
            ctx.beginPath();
            ctx.rect(bx, by, boxWidth, boxHeight);
            ctx.fill();
            ctx.stroke();

            ctx.textAlign = 'left';
            ctx.fillStyle = '#ccc';
            ctx.fillText(`Time: ${timeStr}`, bx + padding, by + padding + 10);
            
            ctx.fillStyle = colors?.momentary || '#00aaff';
            ctx.fillText(mStr, bx + padding, by + padding + 10 + lineHeight);
            
            ctx.fillStyle = colors?.shortTerm || '#00ff88';
            ctx.fillText(sStr, bx + padding, by + padding + 10 + lineHeight * 2);

            // Tooltip Color Logic - Dynamic Max Check
            // We check tolerance here too
            const isGlobalMax = Math.abs(point.tp - this.runningTpMax) < 0.0001;

            if (isGlobalMax && point.tp > this.TP_THRESHOLD) ctx.fillStyle = '#ff3333';
            else if (point.tp > this.TP_THRESHOLD) ctx.fillStyle = '#ffaa00';
            else ctx.fillStyle = '#cccccc';
            
            ctx.fillText(tpStr, bx + padding, by + padding + 10 + lineHeight * 3);
            
            const minLufs = -36;
            const maxLufs = 0;
            const range = maxLufs - minLufs;
            const valToY = (val) => {
                let norm = (val - minLufs) / range;
                norm = Math.max(0, Math.min(1, norm));
                return height - (norm * height);
            };

            const yM = valToY(point.m);
            const yS = valToY(point.s);

            ctx.fillStyle = colors?.momentary || '#00aaff';
            ctx.beginPath();
            ctx.arc(x, yM, 3, 0, Math.PI * 2);
            ctx.fill();

            ctx.fillStyle = colors?.shortTerm || '#00ff88';
            ctx.beginPath();
            ctx.arc(x, yS, 3, 0, Math.PI * 2);
            ctx.fill();
        }
    }

    drawTruePeakMarkers(ctx, height, startIdx, endIdx) {
        for (let i = startIdx; i < endIdx; i++) {
            const point = this.history[i];
            
            // Only show markers for peaks strictly > -0.99 dB
            if (point && point.tp > this.TP_THRESHOLD) {
                const x = (i - this.scrollOffset) * this.zoom;
                
                // Check if this specific point is the Current Running Max
                const isCurrentGlobalMax = Math.abs(point.tp - this.runningTpMax) < 0.0001;
                
                // Red if it's the current global maximum, Orange otherwise
                ctx.fillStyle = isCurrentGlobalMax ? '#ff3333' : '#ffaa00';
                
                // Draw warning triangle at top
                ctx.beginPath();
                ctx.moveTo(x - 3, 0);
                ctx.lineTo(x + 3, 0);
                ctx.lineTo(x, 6);
                ctx.fill();
            }
        }
    }
}